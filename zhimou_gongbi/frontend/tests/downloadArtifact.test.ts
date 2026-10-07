import { test } from 'node:test'
import assert from 'node:assert/strict'
import { validateArchiveDownload } from '../src/utils/downloadArtifact.ts'

test('error bodies and empty downloads are not saved as archives', async () => {
  for (const blob of [new Blob(), new Blob(['{"message":"failed"}'], { type: 'application/json' }), new Blob(['<html>login</html>'], { type: 'text/html' }), new Blob(['not a zip'], { type: 'application/zip' })]) {
    await assert.rejects(validateArchiveDownload(blob))
  }
})
test('ZIP and XLSX containers pass the lightweight file-header gate', async () => {
  await validateArchiveDownload(new Blob([new Uint8Array([80, 75, 3, 4, 1])], { type: 'application/zip' }))
  await validateArchiveDownload(new Blob([new Uint8Array([80, 75, 5, 6])], { type: 'application/octet-stream' }))
})
