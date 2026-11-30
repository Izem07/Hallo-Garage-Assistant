"""Apple Home built into Halo, without Homebridge (HomeKit Accessory Protocol via HAP-python).

Halo shows up in the Home app as one bridge with the garage door and a light button.
Pair it once with the 8-digit setup code shown in Halo > Settings > Apple Home.
Needs: pip install HAP-python. Pairings are kept in halo_homekit.state (never committed).
"""
import asyncio
import logging
import os
import threading

from pyhap.accessory import Accessory, Bridge
from pyhap.accessory_driver import AccessoryDriver
from pyhap.const import CATEGORY_GARAGE_DOOR_OPENER, CATEGORY_SWITCH

logger = logging.getLogger("halo")
PORT = 51827                     # Homebridge uses 51826, so both can run while you switch over
HAP_CURRENT = {"OPEN": 0, "CLOSED": 1, "OPENING": 2, "CLOSING": 3}
HAP_TARGET = {"OPEN": 0, "OPENING": 0, "CLOSED": 1, "CLOSING": 1}


class _Door(Accessory):
    category = CATEGORY_GARAGE_DOOR_OPENER

    def __init__(self, driver, hooks):
        super().__init__(driver, "Garage Door")
        self.hooks = hooks
        svc = self.add_preload_service("GarageDoorOpener")
        self.current = svc.configure_char("CurrentDoorState", value=1)
        self.target = svc.configure_char("TargetDoorState", value=1, setter_callback=self._set_target)
        svc.configure_char("ObstructionDetected", value=False)

    def _set_target(self, value):
        cmd = "open" if value == 0 else "close"
        # The radio takes a moment: send from a thread so the Home app gets its answer at once.
        threading.Thread(target=self.hooks["door"], args=(cmd,), daemon=True).start()


class _Light(Accessory):
    category = CATEGORY_SWITCH

    def __init__(self, driver, hooks):
        super().__init__(driver, "Garage Light")
        self.hooks = hooks
        self.on = self.add_preload_service("Switch").configure_char("On", value=False, setter_callback=self._press)

    def _press(self, value):
        if value:              # a button: press, then flip back off (Halo can't see the light)
            threading.Thread(target=self.hooks["light"], daemon=True).start()
            self.driver.loop.call_later(0.7, self.on.set_value, False)


class HomeKit:
    def __init__(self, state_file: str, hooks: dict):
        """hooks: door(cmd), light(), door_state() -> 'OPEN'|'CLOSED'|'OPENING'|'CLOSING'."""
        self.state_file, self.hooks = state_file, hooks
        self.driver = self.door = self.loop = None
        self.error = None

    def start(self):
        ready = threading.Event()

        def run():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            try:
                self.driver = AccessoryDriver(port=PORT, persist_file=self.state_file, loop=self.loop)
                bridge = Bridge(self.driver, "Halo")
                self.door = _Door(self.driver, self.hooks)
                bridge.add_accessory(self.door)
                bridge.add_accessory(_Light(self.driver, self.hooks))
                self.driver.add_accessory(bridge)
                self.loop.run_until_complete(self.driver.async_start())
                self.error = None
            except Exception as e:
                self.error = f"Apple Home couldn't start: {e}"
                logger.warning(f"[HomeKit] {self.error}")
                ready.set()
                return
            ready.set()
            self.update()
            self.loop.run_forever()

        threading.Thread(target=run, daemon=True, name="homekit").start()
        ready.wait(15)

    def stop(self):
        if self.loop and self.driver:
            fut = asyncio.run_coroutine_threadsafe(self.driver.async_stop(), self.loop)
            try:
                fut.result(10)
            except Exception:
                pass
            self.loop.call_soon_threadsafe(self.loop.stop)
        self.driver = self.door = self.loop = None

    def reset(self):
        """Forget every pairing (remove Halo from the Home app first), with a new setup code."""
        self.stop()
        try:
            os.remove(self.state_file)
        except OSError:
            pass
        self.start()

    def update(self):
        """Push Halo's door state to the Home app (thread-safe)."""
        if not (self.loop and self.door):
            return
        st = self.hooks["door_state"]()
        if st not in HAP_CURRENT:
            return

        def apply():
            self.door.current.set_value(HAP_CURRENT[st])
            self.door.target.set_value(HAP_TARGET[st])
        self.loop.call_soon_threadsafe(apply)

    def info(self) -> dict:
        d = self.driver
        if not d:
            return {"running": False, "error": self.error}
        pin = d.state.pincode
        return {"running": True, "error": self.error, "paired": bool(d.state.paired),
                "code": pin.decode() if isinstance(pin, bytes) else str(pin), "port": PORT}
