// Puerta de contraseña de la app en Vercel (Routing Middleware, plan gratis).
// Corre ANTES de servir cualquier fichero, así que también protege lots.json y
// cards.json: una pantalla de contraseña hecha en JS dentro de index.html los
// dejaría descargables para cualquiera que adivinara la URL.
import { next } from '@vercel/functions';

export const config = { matcher: '/:path*' };

const COOKIE = 'aha_sesion';
const MAX_AGE = 60 * 60 * 24 * 30; // 30 días: se lee en el móvil, no hay que pedirla cada vez

// La cookie lleva un hash de la contraseña, nunca la contraseña. Cambiar
// APP_PASSWORD invalida todas las sesiones abiertas.
async function token(password) {
  const data = new TextEncoder().encode('auction-app:' + password);
  const hash = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function same(a, b) { // tiempo constante: no filtra cuántos caracteres acierta
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

function readCookie(request) {
  const m = (request.headers.get('cookie') || '').match(/(?:^|;\s*)aha_sesion=([0-9a-f]{64})/);
  return m ? m[1] : '';
}

export default async function middleware(request) {
  const password = process.env.APP_PASSWORD;
  // Sin contraseña configurada, cerrado: nunca abierto por defecto.
  if (!password) return new Response('APP_PASSWORD no configurada', { status: 500 });
  const expected = await token(password);
  const url = new URL(request.url);

  if (url.pathname === '/login' && request.method === 'POST') {
    const form = await request.formData();
    if (same(await token(String(form.get('password') || '')), expected)) {
      return new Response(null, {
        status: 303,
        headers: {
          Location: '/',
          'Set-Cookie': `${COOKIE}=${expected}; Path=/; Max-Age=${MAX_AGE}; HttpOnly; Secure; SameSite=Lax`,
        },
      });
    }
    return loginPage(true);
  }
  if (same(readCookie(request), expected)) return next();
  return loginPage(false);
}

function loginPage(failed) {
  // Sin CDN ni fuentes externas, como la app: estilos en línea y fuentes del sistema.
  const html = `<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Subastas</title><style>
:root{color-scheme:light dark;font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:Canvas;color:CanvasText}
form{width:min(320px,86vw);display:grid;gap:12px}
h1{font-size:1.3rem;margin:0 0 4px}
input,button{font:inherit;font-size:1rem;padding:12px;border-radius:10px;border:1px solid #8886}
button{background:#2b5fd9;color:#fff;border:0;font-weight:600}
.err{color:#d33;margin:0}
</style></head><body><form method="post" action="/login">
<h1>Subastas</h1>
<input type="password" name="password" placeholder="Contraseña" autocomplete="current-password" autofocus required>
${failed ? '<p class="err">Contraseña incorrecta</p>' : ''}
<button>Entrar</button></form></body></html>`;
  return new Response(html, {
    status: 401,
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' },
  });
}
