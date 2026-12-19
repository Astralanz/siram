"""Lapisan hardware. SIMULATE=1 -> data palsu (laptop), SIMULATE=0 -> sensor asli (Raspberry Pi)."""
import os, random

SIMULATE = os.getenv("SIMULATE", "1") == "1"
DHT_PIN = int(os.getenv("DHT_PIN", 4))      # nomor BCM (GPIO4)
PUMP_PIN = int(os.getenv("PUMP_PIN", 17))
FAN_PIN = int(os.getenv("FAN_PIN", 27))
ACTIVE_LOW = os.getenv("ACTIVE_LOW", "0") == "1"   # 1 untuk modul relay active-low
SOIL_DRY = int(os.getenv("SOIL_DRY", 21000))        # nilai ADS1115 saat sensor di udara (kalibrasi!)
SOIL_WET = int(os.getenv("SOIL_WET", 10500))        # nilai saat sensor di air


def soil_pct(raw):
    pct = (SOIL_DRY - raw) / (SOIL_DRY - SOIL_WET) * 100
    return round(max(0, min(100, pct)), 1)


class FakeSensors:
    def __init__(self):
        self.soil, self.temp, self.hum = 55.0, 29.0, 65.0
        self.pump = self.fan = False

    def read(self):
        self.soil += 3.0 if self.pump else -0.5          # tanah basah saat pompa nyala, kering pelan2
        self.soil = max(0, min(100, self.soil + random.uniform(-0.2, 0.2)))
        self.temp += random.uniform(-0.3, 0.3) - (0.4 if self.fan else 0) + 0.05
        self.temp = max(24, min(40, self.temp))
        self.hum = max(30, min(95, self.hum + random.uniform(-1, 1)))
        raw = int(SOIL_DRY - self.soil / 100 * (SOIL_DRY - SOIL_WET))
        return dict(soil_raw=raw, soil=round(self.soil, 1), temp=round(self.temp, 1), hum=round(self.hum, 1))

    def set_pump(self, on): self.pump = on
    def set_fan(self, on): self.fan = on


class RealSensors:
    def __init__(self):
        import board, busio, adafruit_dht
        import adafruit_ads1x15.ads1115 as ADS
        from adafruit_ads1x15.analog_in import AnalogIn
        from gpiozero import OutputDevice
        self.dht = adafruit_dht.DHT22(getattr(board, f"D{DHT_PIN}"))
        try:
            self.chan = AnalogIn(ADS.ADS1115(busio.I2C(board.SCL, board.SDA)), ADS.P0)
        except Exception:
            self.chan = None
            print("ADS1115 tidak ditemukan -> kelembapan tanah dummy 60%")
        self._pump = OutputDevice(PUMP_PIN, active_high=not ACTIVE_LOW, initial_value=False)
        self._fan = OutputDevice(FAN_PIN, active_high=not ACTIVE_LOW, initial_value=False)
        self.temp = self.hum = None

    def read(self):
        try:                                              # DHT22 sering gagal baca, pakai nilai terakhir
            self.temp, self.hum = self.dht.temperature, self.dht.humidity
        except RuntimeError:
            pass
        raw = self.chan.value if self.chan else int(SOIL_DRY - 0.6 * (SOIL_DRY - SOIL_WET))

    def set_pump(self, on): self._pump.on() if on else self._pump.off()
    def set_fan(self, on): self._fan.on() if on else self._fan.off()


def get_sensors():
    return FakeSensors() if SIMULATE else RealSensors()
