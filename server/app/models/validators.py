"""Rules for ids, names and addresses."""
import re

# Gym and branch ids have no dashes, so gym-branch-device can always be split back.
NAME = re.compile(r'[a-z0-9]([a-z0-9-]{0,18}[a-z0-9])?')
# A number is the last part of the IP (67 -> x.x.x.67). .1 is skipped because it is usually the router.
NUMBER = re.compile(r'[2-9]|[1-9]\d|1\d\d|2[0-4]\d|25[0-4]')
SUBNET = re.compile(r'(\d{1,3}\.){2}\d{1,3}')


def slug(text):
    return re.sub(r'[^a-z0-9]', '', str(text).lower())[:20]


def display_name(value):
    return str(value or '').strip()[:60]
