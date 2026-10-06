/* Some glyph geometry adapted from Lucide (ISC), copyright Lucide Contributors.
 * Permission to use, copy, modify, and/or distribute this software for any purpose
 * with or without fee is hereby granted, provided that the above copyright notice
 * and this permission notice appear in all copies.
 * THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
 * REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY
 * AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
 * INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
 * LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
 * OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
 * PERFORMANCE OF THIS SOFTWARE.
 */
import type { ReactNode } from 'react'
import { WorkbenchIcon } from './WorkbenchIcon'

type IconName = 'upload' | 'ai' | 'search' | 'clipboard' | 'pin' | 'filter' | 'alert'
const paths: Record<IconName, ReactNode> = {
  upload: <><path d="M12 13v8M4 14.9A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.24M8 17l4-4 4 4" /></>,
  ai: <><rect x="5" y="5" width="14" height="14" rx="2"/><path d="M8 2v3m4-3v3m4-3v3M8 19v3m4-3v3m4-3v3M2 8h3m-3 4h3m-3 4h3m14-8h3m-3 4h3m-3 4h3"/><text x="7.1" y="15.8" fill="currentColor" stroke="none" fontSize="9" fontWeight="700" fontFamily="Arial,sans-serif">AI</text></>,
  search: <><circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 6 6"/></>,
  clipboard: <><rect x="4" y="4" width="16" height="18" rx="2"/><rect x="8" y="2" width="8" height="4" rx="1" fill="white"/><path d="M10 11h6m-6 5h6M7 11h.01M7 16h.01"/></>,
  pin: <><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/></>,
  filter: <path d="M3 4h18l-7 8v7l-4 2v-9Z"/>,
  alert: <><path d="m12 3 10 18H2Z"/><path d="M12 9v5m0 3h.01"/></>,
}

/** Workbench-only reference glyphs; other business pages retain their icon set. */
export function SystemWorkbenchIcon({ name }: { name: IconName | Parameters<typeof WorkbenchIcon>[0]['name'] }) {
  if (!(name in paths)) return <WorkbenchIcon name={name as Parameters<typeof WorkbenchIcon>[0]['name']}/>
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name as IconName]}</svg>
}
