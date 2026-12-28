"""The installation record kept with each device."""

# Saved as typed.
PLAIN = ('serial', 'model', 'installer', 'machineNo', 'installDate', 'adminId', 'userId', 'deviceId', 'accountEmail')
# Encrypted in the database. Only shown when one device's record is opened.
SECRET = ('serverPass', 'adminPass', 'userPass', 'devicePass', 'apiKey', 'accountPass')
# What the laptop agent needs. Nothing else leaves the server.
AGENT = ('ip', 'port', 'location', 'department', 'method', 'type', 'serial')
# What the device list shows.
LIST = AGENT + ('model', 'machineNo', 'installer', 'installDate')

LIMIT = 2000


def only(device, fields):
    return {k: device[k] for k in fields if k in device}
