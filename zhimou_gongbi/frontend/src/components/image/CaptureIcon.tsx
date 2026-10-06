import type { ReactNode } from 'react'

// Lucide line geometry; matches the capture reference's outlined controls.
const paths = {
  cloud: <><path d="M12 13v8m-8-6.101A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="m8 17 4-4 4 4"/></>,
  edit: <path d="M13 21h8M15 5l4 4m2.174-2.188a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/>,
  phone: <><rect width="14" height="20" x="5" y="2" rx="2"/><path d="M12 18h.01"/></>,
  alert: <><circle cx="12" cy="12" r="10" fill="currentColor" stroke="none"/><path d="M12 7v6m0 4h.01" stroke="white" strokeWidth="2"/></>,
  info: <><circle cx="12" cy="12" r="10" fill="currentColor" stroke="none"/><path d="M12 11v6m0-10h.01" stroke="white" strokeWidth="2"/></>,
  upload: <path d="M12 3v12m5-7-5-5-5 5m14 7v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>,
  photo: <><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="1.5"/><path d="m3 17 5-5 4 4 4-6 5 7"/></>,
  file: <><path d="M5 2h9l5 5v15H5zM14 2v6h5M8 12h8M8 16h8"/></>,
  left: <path d="m15 18-6-6 6-6"/>,
  right: <path d="m9 18 6-6-6-6"/>,
  arrow: <path d="M4 12h16m-6-6 6 6-6 6"/>,
  check: <path d="m5 12 4 4L19 6"/>,
  save: <><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h12l4 4v12a2 2 0 0 1-2 2"/><path d="M7 3v6h10V3M7 21v-8h10v8"/></>,
  eye: <><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12"/><circle cx="12" cy="12" r="3"/></>,
} satisfies Record<string, ReactNode>
export function CaptureIcon({ name }: { name: keyof typeof paths }) {
  return <svg className="pc-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}
