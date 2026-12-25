import { NextResponse, type NextRequest } from 'next/server';
import { afterSwitch, chosen, interfaceOf, samePageIn, UI_COOKIE, type Ui } from '@/lib/ui';

/**
 * A redirect to a path on this site. Next.js needs a whole address, and
 * behind the proxy it takes its own (`localhost:3000`) as the site's, so this
 * uses the one the browser asked for. Caddy passes it on.
 */
function goTo(request: NextRequest, path: string, status: number) {
  const host = request.headers.get('x-forwarded-host') ?? request.headers.get('host');
  const scheme = request.headers.get('x-forwarded-proto') ?? request.nextUrl.protocol.slice(0, -1);
  const site = host ? `${scheme}://${host}` : request.nextUrl.origin;
  return NextResponse.redirect(new URL(path, site), status);
}

/**
 * Sends each page in the interface someone chose (#158), before anything is
 * drawn, and saves a new choice.
 */
export function middleware(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  const switching = pathname.match(/^\/interface\/(office|classic)\/?$/);
  if (switching) {
    const ui = switching[1] as Ui;
    // Only a page of this site, so that this cannot send anyone elsewhere.
    let next = new URL('/', request.url);
    try {
      const asked = new URL(request.nextUrl.searchParams.get('next') ?? '/', request.url);
      if (asked.origin === next.origin) next = asked;
    } catch {
      // An address that cannot be read: the start.
    }
    const response = goTo(request, afterSwitch(ui, next.pathname) + next.search, 303);
    // Kept in this browser, not the account: it works before signing in, and
    // signing out keeps it. Browsers keep a cookie for at most 400 days.
    response.cookies.set(UI_COOKIE, ui, {
      path: '/',
      maxAge: 400 * 24 * 60 * 60,
      sameSite: 'lax',
      httpOnly: true,
    });
    return response;
  }

  const ui = chosen(request.cookies.get(UI_COOKIE)?.value);
  const there = interfaceOf(pathname);
  if (there && there !== ui) {
    // A page only one interface has stays open in it.
    const same = samePageIn(ui, pathname);
    if (same) return goTo(request, same + search, 307);
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    '/interface/:ui',
    '/office',
    '/office/:path*',
    '/dashboard',
    '/report/:path*',
    '/rating',
    '/rating/:path*',
    '/portfolio',
    '/alerts',
    '/account',
  ],
};
