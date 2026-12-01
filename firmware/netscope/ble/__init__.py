"""Bluetooth LE link between a NetScope unit and the phone app.  See protocol.py and docs/17-ble-protocol.md.

`protocol` is the wire format, `peripheral` is the unit's side (transport-independent), `central` is a
reference phone side.  The BlueZ adapter that puts the GATT service on the unit's radio is not written.
"""
