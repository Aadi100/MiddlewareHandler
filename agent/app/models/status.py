"""What is true right now. Not saved."""
state, last_error = 'stopped', ''
info = {'title': '', 'devices': []}    # sent by the server


def set_state(value, error=None):
    global state, last_error
    state = value
    if error is not None:
        last_error = error


def find_device(name):
    return next((d for d in info['devices'] if d['name'] == name), None)
