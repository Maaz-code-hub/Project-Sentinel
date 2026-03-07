"""
ACM Simulation — Autonomous Scheduler
Runs a background asyncio loop every LOOP_INTERVAL seconds.

Two-speed design:
  FAST path (every tick):  instant KDTree proximity synthesis → immediate
                            RED/YELLOW conjunction events for debris < 5 km
  SLOW path (every 10 ticks): full TCA screener (2h lookahead, 120s steps)
                               + maneuver planning for predicted conjunctions
"""

import asyncio
import logging
from engine.collision import ConjunctionScreener, COARSE_THRESHOLD_KM, SAMPLE_DT_S
from engine.maneuver  import ManeuverPlanner

logger = logging.getLogger(__name__)

LOOP_INTERVAL_S  = 5.0      # real seconds between scheduler ticks
SIM_DT_PER_TICK  = 300.0   # simulated seconds advanced per tick (fast mode)
SLOW_EVERY_N     = 10       # run full TCA screener every N ticks


class SimulationScheduler:
    """
    Autonomous mission-control loop.
    Runs as a background asyncio task.
    """

    def __init__(self, state_manager, fast_mode: bool = True):
        self.state    = state_manager
        self.fast     = fast_mode
        self._task: asyncio.Task = None
        self._running = False

        # TCA screener: 2h lookahead, 120s steps (manageable computation)
        screener = ConjunctionScreener(
            coarse_threshold=5.0,
            lookahead=7200.0,
            sample_dt=120.0,
        )
        self.planner = ManeuverPlanner(screener)
        self._tick   = 0

    async def start(self):
        """Start the background scheduler loop."""
        self._running = True
        self._task    = asyncio.create_task(self._loop())
        logger.info("SimulationScheduler started")

    async def stop(self):
        """Gracefully stop the scheduler."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("SimulationScheduler stopped")

    async def _loop(self):
        """Main scheduler loop."""
        while self._running:
            try:
                self._tick += 1
                sim_dt = SIM_DT_PER_TICK if self.fast else 60.0

                # 1. Advance simulation time
                self.state.propagate_all(sim_dt)

                # 2. Execute any queued maneuvers
                self.state.execute_pending_maneuvers()

                # 3. FAST: instant proximity synthesis — synthesizes RED/YELLOW for
                #    any debris currently within 5 km of a satellite.
                await asyncio.get_event_loop().run_in_executor(
                    None, self._proximity_refresh
                )

                # 4. SLOW: full TCA screener + maneuver planning (every SLOW_EVERY_N ticks)
                if self._tick % SLOW_EVERY_N == 0:
                    await asyncio.get_event_loop().run_in_executor(
                        None, self._screen_and_plan
                    )

                await asyncio.sleep(LOOP_INTERVAL_S)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scheduler tick error: {e}", exc_info=True)
                await asyncio.sleep(LOOP_INTERVAL_S)

    def _proximity_refresh(self):
        """
        Fast path: synthesise ConjunctionEvents from instant nearest-threat query.
        Any debris currently within 5 km is immediately classified RED/YELLOW/GREEN.
        This runs every tick (~5s wall-clock) so the frontend always has fresh data.
        """
        try:
            # Pass empty list; update_conjunctions synthesises proximity events itself
            self.state.update_conjunctions([])
        except Exception as e:
            logger.error(f"Proximity refresh error: {e}", exc_info=True)

    def _screen_and_plan(self):
        """
        Slow path: full TCA screener + maneuver planning (runs every ~50s wall-clock).
        """
        try:
            sat_data = {
                sid: {
                    "state":   sat["state"],
                    "prop":    sat["prop"],
                    "nominal": sat["nominal"],
                }
                for sid, sat in self.state.satellites.items()
            }

            maneuvers = self.planner.plan_for_conjunctions(
                sat_data,
                self.state.debris,
                self.state.sim_time,
            )

            # Get TCA-based events from screener
            screener = ConjunctionScreener(
                coarse_threshold=5.0,
                lookahead=7200.0,
                sample_dt=120.0,
            )
            tca_events = screener.screen(
                {sid: sat["state"] for sid, sat in self.state.satellites.items()},
                self.state.debris,
            )

            # Merge TCA events with proximity synthesis
            self.state.update_conjunctions(tca_events)

            # Queue planned maneuvers
            for m in maneuvers:
                sid = m.satellite_id
                if sid in self.state.satellites:
                    queue = self.state.satellites[sid]["maneuver_queue"]
                    if not any(q["burn_id"] == m.burn_id for q in queue):
                        queue.append({
                            "burn_id":      m.burn_id,
                            "satellite_id": sid,
                            "burn_time_s":  m.burn_time_s,
                            "delta_v_eci":  {
                                "x": m.delta_v_eci[0],
                                "y": m.delta_v_eci[1],
                                "z": m.delta_v_eci[2],
                            },
                            "purpose": m.purpose,
                            "status":  "PENDING",
                        })

            self.state.stats.total_maneuvers_planned += len(maneuvers)

            if maneuvers or tca_events:
                logger.info(
                    f"[t={self.state.sim_time/3600:.2f}h] "
                    f"TCA={len(tca_events)}, Maneuvers={len(maneuvers)}"
                )

        except Exception as e:
            logger.error(f"Screen/plan error: {e}", exc_info=True)
