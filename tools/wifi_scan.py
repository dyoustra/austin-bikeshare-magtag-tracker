"""Diagnostic: list visible networks with auth mode and band.

Copy to CIRCUITPY as main.py when a network will not connect. CircuitPython
cannot join WPA2-Enterprise or captive-portal networks -- wifi.radio.connect
takes no identity or EAP parameters -- so this distinguishes "wrong password"
from "impossible network".

The ESP32-S2 is 2.4GHz only and cannot see 5GHz networks at all, so a
missing SSID here usually means it is 5GHz-only.
"""

import time

import wifi

print("MAC:", ":".join("%02X" % b for b in wifi.radio.mac_address))
print()
print("%-32s %-6s %-4s %s" % ("SSID", "RSSI", "CH", "AUTH"))
print("-" * 70)
for net in wifi.radio.start_scanning_networks():
    auth = ", ".join(str(a).split(".")[-1] for a in net.authmode)
    print("%-32s %-6d %-4d %s" % (net.ssid[:32], net.rssi, net.channel, auth))
wifi.radio.stop_scanning_networks()
print("-" * 70)
print("ENTERPRISE           -> cannot connect (no EAP support)")
print("OPEN + login page    -> cannot connect (no captive portal support)")
print("WPA2 / PSK           -> works")
print()
print("If the network needs device registration, register the MAC above.")

while True:
    time.sleep(10)
