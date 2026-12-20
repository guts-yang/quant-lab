// @author panhaonan@myhexin.com
export const docsOrigin = 'https://fuyao.aicubes.cn';
export const docsFrameUrl = `${docsOrigin}/docs/?embed=dsh`;
const messageType = 'hithink-finance:open-external';

export function docsFrameName(location = globalThis.location) {
  let origin = location?.origin;
  if (location?.protocol === 'dsh-app:' && (!origin || origin === 'null')) origin = 'dsh-app://app';
  if (!origin || origin === 'null') return 'hithink-finance-dsh-docs';
  return `hithink-finance-dsh-docs|${origin}`;
}

function validAnchor(hash) {
  return !hash || /^[\p{L}\p{N}\p{M}_.:-]+$/u.test(decodeURIComponent(hash.slice(1)));
}

function officialPath(path, allowLogin) {
  if (typeof path !== 'string' || path.length > 4096 || !path.startsWith('/')
    || path.startsWith('//') || /[\u0000-\u0020\u007f\\]/u.test(path)) return null;
  try {
    const url = new URL(path, docsOrigin);
    const pathname = path.split(/[?#]/u)[0];
    const decoded = decodeURIComponent(pathname);
    if (url.origin !== docsOrigin || url.username || url.password || url.pathname !== pathname
      || !/^\/[\p{L}\p{N}\p{M}_./:-]*$/u.test(decoded)
      || decoded.includes('//') || decoded.split('/').some((part) => part === '.' || part === '..')
      || !validAnchor(url.hash)) return null;
    const login = pathname === '/login/';
    if (!(pathname === '/admin/' || pathname === '/playground/' || pathname.startsWith('/docs/')
      || (allowLogin && login))) return null;
    if (path.includes('?')) {
      if (!login) return null;
      const from = url.searchParams.get('from');
      if (!from || url.search !== `?from=${encodeURIComponent(from)}` || !officialPath(from, false)) return null;
    }
    return url.href;
  } catch {
    return null;
  }
}

export function docsExternalUrl(path) {
  return officialPath(path, true);
}

export function docsMessageUrl(event, frameWindow, visible) {
  if (!visible || !frameWindow || event.source !== frameWindow || event.origin !== docsOrigin) return null;
  const message = event.data;
  if (!message || typeof message !== 'object' || Array.isArray(message)
    || Object.keys(message).length !== 2 || message.type !== messageType) return null;
  return docsExternalUrl(message.path);
}

export function openDocsExternal(browser, url, desktop) {
  if (!url?.startsWith(docsOrigin) || docsExternalUrl(url.slice(docsOrigin.length)) !== url) return false;
  let popup;
  try {
    if (desktop) {
      browser.open(url, '_blank', 'noopener,noreferrer');
      return true;
    }
    popup = browser.open('about:blank', '_blank');
    if (!popup) return false;
    popup.opener = null;
    popup.location.replace(url);
    return true;
  } catch {
    popup?.close();
    return false;
  }
}
