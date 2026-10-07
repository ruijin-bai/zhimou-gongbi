import {preview} from 'vite'
const server=await preview({preview:{host:'127.0.0.1',port:3933,strictPort:true}})
process.env.MOBILE_TEST_BASE='http://127.0.0.1:3933'
try {await import('./mobileCapture.e2e.mjs');await import('./mobileWorkbench.e2e.mjs');await import('./mobileIssues.e2e.mjs');await import('./mobileVoice.e2e.mjs');await import('./mobileMoments.e2e.mjs')}finally{await new Promise(resolve=>server.httpServer.close(resolve))}
