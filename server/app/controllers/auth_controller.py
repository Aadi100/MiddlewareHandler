"""Sign in and sign out."""
import re
from urllib.parse import parse_qs

from ..services import auth
from ..services.http import reply
from ..views import render


async def login(req, reader, writer):
    ip = req.get('x-forwarded-for', writer.get_extra_info('peername')[0]).split(',')[-1].strip()
    if auth.blocked(ip):
        return await reply(writer, '429 Too Many Requests', render.login('Too many attempts. Wait 10 minutes.'))
    size = int(req.get('content-length', '0'))
    if not 0 <= size <= 2000:
        return await reply(writer, '413 Payload Too Large')
    form = parse_qs((await reader.readexactly(size)).decode('utf-8', 'replace'))
    if not auth.check_password(ip, form.get('password', [''])[0]):
        return await reply(writer, '401 Unauthorized', render.login('Wrong password.'))
    nxt = form.get('next', ['/'])[0]
    nxt = nxt if re.fullmatch(r'(/[a-z0-9-]{1,20}){3}', nxt) else '/'
    await reply(writer, '303 See Other', headers=[('Location', nxt), ('Set-Cookie', auth.session_cookie())])


async def logout(writer):
    await reply(writer, '303 See Other', headers=[('Location', '/'), ('Set-Cookie', auth.expired_cookie())])
