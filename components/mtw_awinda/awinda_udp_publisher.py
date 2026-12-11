#!/usr/bin/env python3
import json
import math
import os
import signal
import socket
import sys
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import yaml
import xsensdeviceapi as xda


DEFAULT_DEVICES_YAML = Path(__file__).resolve().with_name("devices.yaml")
DEVICES_YAML = Path(os.environ.get("AWINDA_DEVICES_PATH", str(DEFAULT_DEVICES_YAML))).expanduser()
ENABLE_LOG = True
RADIO_CHANNEL = 25
UPDATE_RATE_HZ = 60
PUBLISH_RATE_HZ = 30
STALE_AFTER_SECONDS = 1.0
BATTERY_INTERVAL_SECONDS = 20.0
STOP_REQUESTED = False

UDP_HOST = os.environ.get("AWINDA_UDP_HOST", "127.0.0.1")
UDP_PORT = int(os.environ.get("AWINDA_UDP_PORT", "5000"))

# Available data to collect.
# To disable a data item, comment its line with #.
COLLECT_DATA = {
    "packet_counter",
    "sample_time_fine",
    "sample_time_coarse",
#    "utc_time",
#    "status",
#    "rssi",
    "quaternion",
    "euler",
    "acceleration",
    "gyroscope",
    "magnetic_field",
    "free_acceleration",
    "pressure",
    "delta_v",
    "delta_q",
    "temperature",
    "battery",
}


@dataclass(frozen=True)
class Sensor:
    suffix: str
    tag: str
    name: str
    enabled: bool


def log(text):
    if not globals().get("ENABLE_LOG", False):
        return
    print(text, file=sys.stderr, flush=True)


def request_shutdown(signum, _frame):
    global STOP_REQUESTED
    if STOP_REQUESTED:
        return
    STOP_REQUESTED = True
    signal_name = signal.Signals(signum).name
    log("Received %s, shutting down Awinda UDP publisher..." % signal_name)


def shutdown_requested():
    return STOP_REQUESTED


def xs_text(value):
    if hasattr(value, "toXsString"):
        value = value.toXsString()
    return str(value)


def xs_list(xs_array):
    return [xs_array[i] for i in range(xs_array.size())]


def vector3(value):
    return [float(value[0]), float(value[1]), float(value[2])]


def vector4(value):
    return [float(value[0]), float(value[1]), float(value[2]), float(value[3])]


def load_configured_sensors(devices_yaml):
    data = yaml.safe_load(Path(devices_yaml).read_text())
    if not isinstance(data, dict):
        raise RuntimeError("devices.yaml must contain a YAML mapping")
    id_prefix = str(data.get("id_prefix", "")).upper()
    sensors = []

    entries = data.get("devices")
    if not isinstance(entries, list):
        raise RuntimeError("devices.yaml needs a top-level devices list")
    for item in entries:
        if not isinstance(item, dict):
            raise RuntimeError("Every devices.yaml entry must be a YAML mapping")
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            raise RuntimeError("Sensor enabled values must be true or false")
        sensors.append(
            Sensor(
                suffix=str(item["suffix"]).upper(),
                tag=str(item["tag"]),
                name=str(item["name"]),
                enabled=enabled,
            )
        )

    if not sensors:
        raise RuntimeError("No sensor found in %s" % devices_yaml)
    if any(not sensor.suffix for sensor in sensors) or len({sensor.suffix for sensor in sensors}) != len(sensors):
        raise RuntimeError("Every MTw needs a unique, non-empty suffix")
    return id_prefix, sensors


def load_enabled_sensors(devices_yaml):
    id_prefix, configured = load_configured_sensors(devices_yaml)
    sensors = [sensor for sensor in configured if sensor.enabled]
    if not sensors:
        raise RuntimeError("No enabled sensor found in %s" % devices_yaml)
    return id_prefix, sensors


def match_sensor(device_id, id_prefix, sensors):
    text = xs_text(device_id).upper()
    if id_prefix and not text.startswith(id_prefix):
        return None
    for sensor in sensors:
        if text.endswith(sensor.suffix):
            return sensor
    return None


def output_config(items):
    config = xda.XsOutputConfigurationArray()
    for data_identifier, frequency in items:
        config.push_back(xda.XsOutputConfiguration(data_identifier, frequency))
    return config


def collect(name):
    return name in COLLECT_DATA


def make_output_config():
    items = []

    if collect("packet_counter"):
        items.append((xda.XDI_PacketCounter, 0))
    if collect("sample_time_fine"):
        items.append((xda.XDI_SampleTimeFine, 0))
    if collect("sample_time_coarse"):
        items.append((xda.XDI_SampleTimeCoarse, 0))
    if collect("utc_time"):
        items.append((xda.XDI_UtcTime, 0))
    if collect("status"):
        items.append((xda.XDI_StatusWord, 0))
    if collect("rssi"):
        items.append((xda.XDI_Rssi, 0))

    if collect("quaternion"):
        items.append((xda.XDI_Quaternion, UPDATE_RATE_HZ))
    elif collect("euler"):
        items.append((xda.XDI_EulerAngles, UPDATE_RATE_HZ))

    if collect("acceleration"):
        items.append((xda.XDI_Acceleration, UPDATE_RATE_HZ))
    if collect("gyroscope"):
        items.append((xda.XDI_RateOfTurn, UPDATE_RATE_HZ))
    if collect("magnetic_field"):
        items.append((xda.XDI_MagneticField, UPDATE_RATE_HZ))
    if collect("free_acceleration"):
        items.append((xda.XDI_FreeAcceleration, UPDATE_RATE_HZ))
    if collect("pressure"):
        items.append((xda.XDI_BaroPressure, min(UPDATE_RATE_HZ, 50)))
    if collect("delta_v"):
        items.append((xda.XDI_DeltaV, UPDATE_RATE_HZ))
    if collect("delta_q"):
        items.append((xda.XDI_DeltaQ, UPDATE_RATE_HZ))
    if collect("temperature"):
        items.append((xda.XDI_Temperature, 1))

    if not items:
        raise RuntimeError("No data item enabled in COLLECT_DATA")
    return output_config(items)


class Callback(xda.XsCallback):
    def __init__(self, device, sensor):
        xda.XsCallback.__init__(self)
        self.device = device
        self.sensor = sensor
        self.packets = deque(maxlen=1000)
        self.battery_percent = None
        self.lock = Lock()

    def onLiveDataAvailable(self, dev, packet):
        arrival = time.monotonic()
        host_time = time.time()
        with self.lock:
            self.packets.append((xda.XsDataPacket(packet), arrival, host_time))

    def onInfoResponse(self, dev, request):
        if int(request) != int(xda.XIR_BatteryLevel):
            return
        with self.lock:
            self.battery_percent = int(dev.batteryLevel())

    def pop_packets(self):
        with self.lock:
            packets = list(self.packets)
            self.packets.clear()
        return packets

    def get_battery_percent(self):
        with self.lock:
            return self.battery_percent


def find_awinda_port():
    for port in xs_list(xda.XsScanner_scanPorts()):
        if port.deviceId().isWirelessMaster():
            return port
    raise RuntimeError("Awinda Station/Dongle not found")


def open_port(control, port):
    if control.openPort(port.portName(), int(port.baudrate())):
        return
    raise RuntimeError("Could not open port %s" % port.portName())


def connected_enabled_ids(control, master, id_prefix, sensors):
    connected = {}
    for device_id in xs_list(control.deviceIds()):
        if not device_id.isMtw():
            continue
        sensor = match_sensor(device_id, id_prefix, sensors)
        if sensor is None:
            continue
        master.setDeviceAccepted(device_id)
        connected[sensor.suffix] = device_id
    return connected


def wait_for_sensors(control, master, id_prefix, sensors, timeout, policy):
    expected = {sensor.suffix for sensor in sensors}
    deadline = time.monotonic() + timeout

    log("Discovering enabled MTws for up to %s seconds (%s)." % (timeout, policy))
    while not shutdown_requested():
        connected = connected_enabled_ids(control, master, id_prefix, sensors)
        missing = sorted(expected - set(connected))

        log("Connected: %s" % (", ".join(sorted(connected)) or "none"))
        if not missing:
            log("All enabled sensors connected. Starting data readout.")
            return connected

        log("Missing: %s" % ", ".join(missing))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if connected and policy == "available":
                log("Starting partial capture. Missing enabled MTws: " + ", ".join(missing))
                return connected
            raise RuntimeError("Awinda discovery timed out. Missing enabled MTws: " + ", ".join(missing))
        time.sleep(min(1, remaining))

    log("Shutdown requested before all enabled sensors connected.")
    return None


def pressure_fields(value):
    pressure = getattr(value, "m_pressure", value)
    fields = {"pressure_pa": float(pressure)}
    age = getattr(value, "m_pressureAge", None)
    if age is not None:
        fields["pressure_age"] = int(age)
    return fields


def utc_time_fields(value):
    return {
        "year": int(value.m_year),
        "month": int(value.m_month),
        "day": int(value.m_day),
        "hour": int(value.m_hour),
        "minute": int(value.m_minute),
        "second": int(value.m_second),
        "nano": int(value.m_nano),
        "valid": int(value.m_valid),
        "utc_offset": int(value.m_utcOffset),
    }


def packet_to_data(packet, host_time):
    data = {"host_time": host_time}

    if collect("packet_counter"):
        if packet.containsPacketCounter():
            data["packet_counter"] = int(packet.packetCounter())
        if packet.containsPacketCounter32():
            data["packet_counter_32"] = int(packet.packetCounter32())

    if collect("sample_time_fine") and packet.containsSampleTimeFine():
        data["sample_time_fine"] = int(packet.sampleTimeFine())

    if collect("sample_time_coarse") and packet.containsSampleTimeCoarse():
        data["sample_time_coarse"] = int(packet.sampleTimeCoarse())

    if collect("utc_time") and packet.containsUtcTime():
        data["utc_time"] = utc_time_fields(packet.utcTime())

    if collect("status") and packet.containsStatus():
        data["status"] = int(packet.status())

    if collect("rssi") and packet.containsRssi():
        data["rssi"] = int(packet.rssi())

    if packet.containsOrientation():
        if collect("quaternion"):
            data["quaternion"] = vector4(packet.orientationQuaternion())
        if collect("euler"):
            euler = packet.orientationEuler()
            data["euler_deg"] = {
                "roll": float(euler.x()),
                "pitch": float(euler.y()),
                "yaw": float(euler.z()),
            }

    if collect("acceleration") and packet.containsCalibratedAcceleration():
        data["acc_m_s2"] = vector3(packet.calibratedAcceleration())

    if collect("gyroscope") and packet.containsCalibratedGyroscopeData():
        data["gyr_rad_s"] = vector3(packet.calibratedGyroscopeData())

    if collect("magnetic_field") and packet.containsCalibratedMagneticField():
        data["mag"] = vector3(packet.calibratedMagneticField())

    if collect("free_acceleration") and packet.containsFreeAcceleration():
        data["free_acc_m_s2"] = vector3(packet.freeAcceleration())

    if collect("pressure") and packet.containsPressure():
        data.update(pressure_fields(packet.pressure()))

    if collect("delta_v") and packet.containsVelocityIncrement():
        data["delta_v_m_s"] = vector3(packet.velocityIncrement())

    if collect("delta_q") and packet.containsOrientationIncrement():
        data["delta_q"] = vector4(packet.orientationIncrement())

    if collect("temperature") and packet.containsTemperature():
        data["temperature_c"] = float(packet.temperature())

    return data


def base_mtw(device_id, sensor):
    return {
        "id": xs_text(device_id),
        "suffix": sensor.suffix,
        "tag": sensor.tag,
        "name": sensor.name,
    }


def build_package(package_count, prefix_id, sensors, latest, arrivals):
    present = [sensor.suffix for sensor in sensors if sensor.suffix in latest]
    received_at = [arrivals[suffix] for suffix in present]
    return {
        "timestamp": time.time(),
        "packet_count": package_count,
        "prefix_id": prefix_id,
        "MTw": [latest[suffix] for suffix in present],
        "missing_enabled": [sensor.suffix for sensor in sensors if sensor.suffix not in latest],
        "host_arrival_spread_ms": (
            round((max(received_at) - min(received_at)) * 1000, 3) if len(received_at) > 1 else None
        ),
    }


def stale_suffixes(sensors, last_data_times, now):
    stale = []
    for sensor in sensors:
        last_data_time = last_data_times.get(sensor.suffix)
        if last_data_time is None or now - last_data_time > STALE_AFTER_SECONDS:
            stale.append(sensor.suffix)
    return stale


def configure_device_output(device, sensor):
    if device.setOutputConfiguration(make_output_config()):
        return
    raise RuntimeError(
        "Could not configure all outputs for %s. "
        "Try commenting out some lines in COLLECT_DATA at the top of the file." % sensor.suffix
    )


def send_udp_frame(sock, package, package_count):
    payload = json.dumps(package, separators=(",", ":")).encode("utf-8")
    sock.sendto(payload, (UDP_HOST, UDP_PORT))


def main():
    policy = os.environ.get("AWINDA_CAPTURE_POLICY", "all_enabled")
    timeout = float(os.environ.get("AWINDA_DISCOVERY_SECONDS", "15"))
    if policy not in ("all_enabled", "available"):
        raise RuntimeError("awinda.capture_policy must be all_enabled or available")
    if not math.isfinite(timeout) or timeout < 0:
        raise RuntimeError("awinda.discovery_timeout_seconds must be finite and non-negative")
    log("Using devices file: %s" % DEVICES_YAML)
    log("Publishing synchronized MTw frames to udp://%s:%s" % (UDP_HOST, UDP_PORT))

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    id_prefix, sensors = load_enabled_sensors(DEVICES_YAML)
    control = xda.XsControl_construct()
    if not control:
        raise RuntimeError("Could not create XsControl")

    master = None
    callbacks = []
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        port = find_awinda_port()
        open_port(control, port)

        master = control.device(port.deviceId())
        if not master:
            raise RuntimeError("Could not open Awinda master")

        if not master.gotoConfig():
            raise RuntimeError("Could not put Awinda in config mode")

        if master.isRadioEnabled():
            master.disableRadio()
        if not master.enableRadio(RADIO_CHANNEL):
            raise RuntimeError("Could not enable radio on channel %s" % RADIO_CHANNEL)

        connected = wait_for_sensors(control, master, id_prefix, sensors, timeout, policy)
        if connected is None:
            return

        if not master.setUpdateRate(UPDATE_RATE_HZ):
            raise RuntimeError("Could not set update rate to %s Hz" % UPDATE_RATE_HZ)

        by_suffix = {sensor.suffix: sensor for sensor in sensors}
        for suffix, device_id in connected.items():
            device = control.device(device_id)
            sensor = by_suffix[suffix]
            configure_device_output(device, sensor)
            callback = Callback(device, sensor)
            device.addCallbackHandler(callback)
            callbacks.append(callback)

        if not master.gotoMeasurement():
            raise RuntimeError("Could not start measurement mode")

        latest = {}
        last_data_times = {}
        received_counts = {sensor.suffix: 0 for sensor in sensors}
        publish_interval = 1.0 / PUBLISH_RATE_HZ
        next_publish = time.monotonic()
        next_wait_log = time.monotonic()
        last_battery_request = 0.0
        package_count = 0

        log("Reading data and aggregating the latest received samples into UDP JSON frames.")

        while not shutdown_requested():
            now = time.monotonic()

            if collect("battery") and now - last_battery_request >= BATTERY_INTERVAL_SECONDS:
                for callback in callbacks:
                    callback.device.requestBatteryLevel()
                last_battery_request = now

            for callback in callbacks:
                suffix = callback.sensor.suffix
                for packet, arrival, host_time in callback.pop_packets():
                    row = base_mtw(callback.device.deviceId(), callback.sensor)
                    row.update(packet_to_data(packet, host_time))
                    battery_percent = callback.get_battery_percent()
                    if collect("battery") and battery_percent is not None:
                        row["battery_percent"] = battery_percent
                    received_counts[suffix] += 1
                    row["packets_received"] = received_counts[suffix]
                    last_data_times[suffix] = arrival
                    latest[suffix] = row

            stale_data = stale_suffixes(sensors, last_data_times, now)
            for suffix in stale_data:
                latest.pop(suffix, None)
            if stale_data and now >= next_wait_log:
                log("Missing fresh data: %s" % ", ".join(stale_data))
                next_wait_log = now + 1.0
            if not latest or (stale_data and policy == "all_enabled"):
                time.sleep(0.002)
                continue

            if now >= next_publish:
                package_count += 1
                package = build_package(package_count, id_prefix, sensors, latest, last_data_times)
                send_udp_frame(sock, package, package_count)
                next_publish = now + publish_interval

            time.sleep(0.002)

    finally:
        log("Stopping Awinda measurement and closing serial...")
        for callback in callbacks:
            try:
                callback.device.removeCallbackHandler(callback)
            except Exception:
                pass

        if master:
            try:
                master.gotoConfig()
                if master.isRadioEnabled():
                    master.disableRadio()
            except Exception:
                pass

        control.close()
        sock.close()
        log("Awinda UDP publisher shutdown complete.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Interrupted")
    except Exception as exc:
        log("ERROR: %s" % exc)
        raise SystemExit(1)
