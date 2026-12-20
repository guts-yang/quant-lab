// @author panhaonan@myhexin.com
import { createElement as h, useEffect, useRef, useState } from 'react';
import { docsFrameName, docsFrameUrl, docsMessageUrl, openDocsExternal } from './docs-external.js';

export function DocsReference({ isVisible }) {
  const frame = useRef(null);
  const [fallback, setFallback] = useState(null);
  useEffect(() => {
    if (!isVisible) return;
    const receive = (event) => {
      const url = docsMessageUrl(event, frame.current?.contentWindow, isVisible);
      if (!url) return;
      const desktop = 'dshDesktop' in globalThis || globalThis.location?.protocol === 'dsh-app:';
      setFallback(openDocsExternal(window, url, desktop) ? null : url);
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, [isVisible]);
  return h('div', { className: 'hf-docs-reference' },
    fallback && h('p', { className: 'hf-docs-external', role: 'status' },
      '请在浏览器中继续：',
      h('a', { href: fallback, target: '_blank', rel: 'noopener noreferrer' }, '打开官网')),
    h('iframe', { ref: frame, className: 'hf-docs-frame', src: docsFrameUrl, name: docsFrameName(),
      title: '同花顺金融数据官方接口文档', referrerPolicy: 'no-referrer',
      sandbox: 'allow-scripts allow-same-origin allow-forms' }));
}
