"""Read-only hardware telemetry: Waveshare UPS HAT (D), Pi thermals, HID probe, and network info."""

from __future__ import annotations

import os
import re
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

# CH9329 GET_INFO command frame (read-only, zero HID input generated)
CH9329_GET_INFO_FRAME = bytes([0x57, 0xAB, 0x00, 0x01, 0x00, 0x03])
_SYSFS_THERMAL_PATH = Path("/sys/class/thermal/thermal_zone0/temp")


def estimate_battery_pct(ocv_v: float) -> float:
    """Rough linear SoC mapping for 1S2P 21700 Li-ion pack (3.0V empty .. 4.2V full)."""
    return round(max(0.0, min(100.0, (ocv_v - 3.0) / (4.2 - 3.0) * 100.0)), 1)


def _read_word_be(bus: Any, addr: int, reg: int) -> int:
    raw = bus.read_word_data(addr, reg)
    return ((raw & 0xFF) << 8) | (raw >> 8)


def _run_cmd(args: list[str], timeout: float = 1.5) -> str | None:
    try:
        out = subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=timeout)
        return out.decode("utf-8", errors="replace").strip()
    except Exception:
        return None


def _read_sysfs_soc_temp_c() -> float | None:
    try:
        if _SYSFS_THERMAL_PATH.exists():
            milli_c = int(_SYSFS_THERMAL_PATH.read_text(encoding="utf-8").strip())
            return round(milli_c / 1000.0, 1)
    except Exception:
        pass
    return None


class PowerMonitor:
    """Thread-safe, TTL-cached reader for UPS HAT (D) I2C telemetry, Pi thermals, and network info."""

    def __init__(
        self,
        i2c_bus: int = 1,
        ina219_addr: int = 0x43,
        mcu_addr: int = 0x2D,
        shunt_ohms: float = 0.01,
        serial_port: str = "/dev/ttyUSB0",
        serial_baud: int = 9600,
        cache_ttl_s: float = 1.0,
    ) -> None:
        self.i2c_bus = i2c_bus
        self.ina219_addr = ina219_addr
        self.mcu_addr = mcu_addr
        self.shunt_ohms = shunt_ohms
        self.serial_port = serial_port
        self.serial_baud = serial_baud
        self._cache_ttl_s = max(0.0, float(cache_ttl_s))
        self._lock = threading.Lock()
        self._ups_cache: tuple[float, dict[str, Any]] | None = None
        self._thermals_cache: tuple[float, dict[str, Any]] | None = None
        self._net_cache: tuple[float, dict[str, Any]] | None = None

    def read_ups_status(self) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            if self._ups_cache is not None and (now - self._ups_cache[0]) < self._cache_ttl_s:
                return dict(self._ups_cache[1])
            result = self._read_ups_uncached()
            self._ups_cache = (time.monotonic(), dict(result))
            return result

    def _read_ups_uncached(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "online": False,
            "ina219_addr": hex(self.ina219_addr),
            "mcu_addr": hex(self.mcu_addr),
            "mcu_online": False,
            "state": "unknown",
            "bus_v": None,
            "shunt_mv": None,
            "current_a": None,
            "power_w": None,
            "ocv_est_v": None,
            "battery_pct": None,
            "low_battery_warn": False,
            "error": None,
        }
        try:
            import smbus2  # type: ignore

            with smbus2.SMBus(self.i2c_bus) as bus:
                shunt_raw = struct.unpack(
                    ">h", struct.pack(">H", _read_word_be(bus, self.ina219_addr, 0x01))
                )[0]
                bus_raw = _read_word_be(bus, self.ina219_addr, 0x02)
                bus_v = (bus_raw >> 3) * 0.004
                shunt_mv = shunt_raw * 0.01
                # Positive shunt => discharging out of battery; negative => charging into battery
                current_a = (shunt_mv / 1000.0) / self.shunt_ohms
                power_w = bus_v * abs(current_a)
                ocv_est_v = bus_v + (0.045 * current_a)
                pct = estimate_battery_pct(ocv_est_v)

                if current_a < -0.05:
                    state = "charging"
                elif current_a > 0.05:
                    state = "discharging"
                else:
                    state = "full_or_idle"

                mcu_online = False
                try:
                    bus.read_byte_data(self.mcu_addr, 0x02)
                    mcu_online = True
                except Exception:
                    mcu_online = False

                result.update(
                    {
                        "online": True,
                        "mcu_online": mcu_online,
                        "state": state,
                        "bus_v": round(bus_v, 3),
                        "shunt_mv": round(shunt_mv, 3),
                        "current_a": round(current_a, 3),
                        "power_w": round(power_w, 2),
                        "ocv_est_v": round(ocv_est_v, 3),
                        "battery_pct": pct,
                        "low_battery_warn": pct < 15.0 and state == "discharging",
                    }
                )
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
        return result

    def read_pi_thermals(self) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            if self._thermals_cache is not None and (now - self._thermals_cache[0]) < self._cache_ttl_s:
                return dict(self._thermals_cache[1])
            result = self._read_thermals_uncached()
            self._thermals_cache = (time.monotonic(), dict(result))
            return result

    def _read_thermals_uncached(self) -> dict[str, Any]:
        # Prefer direct sysfs thermal_zone0 read (<0.1ms, zero subprocess); fallback to vcgencmd
        temp_c = _read_sysfs_soc_temp_c()
        if temp_c is None:
            temp_out = _run_cmd(["vcgencmd", "measure_temp"])
            if temp_out:
                m = re.search(r"([0-9]+(?:\.[0-9]+)?)", temp_out)
                if m:
                    temp_c = float(m.group(1))
        throttled: str | None = None
        undervoltage_now = False
        thr_out = _run_cmd(["vcgencmd", "get_throttled"])
        if thr_out:
            m = re.search(r"(0x[0-9a-fA-F]+)", thr_out)
            if m:
                throttled = m.group(1)
                try:
                    undervoltage_now = bool(int(throttled, 16) & 0x1)
                except ValueError:
                    pass
        return {
            "soc_temp_c": temp_c,
            "throttled": throttled,
            "undervoltage_now": undervoltage_now,
        }

    def probe_hid_readonly(self) -> dict[str, Any]:
        """Read-only CH9329 GET_INFO probe; never sends keyboard or mouse events."""
        exists = os.path.exists(self.serial_port)
        result: dict[str, Any] = {
            "port": self.serial_port,
            "port_exists": exists,
            "online": False,
            "usb_connected": False,
            "chip_version": None,
            "mode": "readonly_probe_stage2",
            "error": None,
        }
        if not exists:
            return result
        try:
            import serial  # type: ignore

            with serial.Serial(self.serial_port, self.serial_baud, timeout=0.6) as ser:
                ser.reset_input_buffer()
                ser.write(CH9329_GET_INFO_FRAME)
                resp = ser.read(14)
            if len(resp) >= 7 and resp[:2] == b"\x57\xab" and resp[3] == 0x81:
                result.update(
                    {
                        "online": True,
                        "chip_version": f"0x{resp[5]:02x}",
                        "usb_connected": bool(resp[6]),
                    }
                )
            else:
                result["error"] = f"unexpected_resp:{resp.hex()}"
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
        return result

    def read_network_info(self) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            net_ttl = max(5.0, self._cache_ttl_s)
            if self._net_cache is not None and (now - self._net_cache[0]) < net_ttl:
                return dict(self._net_cache[1])
            hostname = socket.gethostname()
            ip_list: list[str] = []
            ip_out = _run_cmd(["hostname", "-I"])
            if ip_out:
                ip_list = [tok for tok in ip_out.split() if "." in tok]
            ssid = _run_cmd(["iwgetid", "-r"]) or None
            result = {
                "hostname": hostname,
                "mdns": f"{hostname}.local",
                "ips": ip_list,
                "wifi_ssid": ssid,
            }
            self._net_cache = (time.monotonic(), dict(result))
            return result

    def snapshot_all(self, include_hid: bool = False) -> dict[str, Any]:
        snap: dict[str, Any] = {
            "ups": self.read_ups_status(),
            "thermals": self.read_pi_thermals(),
            "network": self.read_network_info(),
        }
        if include_hid:
            snap["hid"] = self.probe_hid_readonly()
        return snap
