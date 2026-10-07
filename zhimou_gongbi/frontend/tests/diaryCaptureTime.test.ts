import {test} from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'

for (const zone of ['Asia/Shanghai', 'America/Los_Angeles', 'UTC']) {
  test(`diary supplemental capture retains server evidence day in ${zone}`, () => {
    const child = spawnSync(process.execPath, ['--input-type=module', '-e', `
      import assert from 'node:assert/strict';
      import {diaryCaptureLocalTime} from './src/mobile/diaryCaptureTime.ts';
      for (const now of ['2026-10-06T22:00:00Z', '2026-10-07T02:00:00Z']) {
        const local=diaryCaptureLocalTime('2026-10-07',new Date(now));
        assert.equal(new Date(local).toISOString().slice(0,10),'2026-10-07');
      }
      assert.throws(()=>diaryCaptureLocalTime('2026-02-30'));
      assert.throws(()=>diaryCaptureLocalTime('invalid'));
    `], {cwd:process.cwd(),env:{...process.env,TZ:zone},encoding:'utf8'})
    assert.equal(child.status,0,child.stderr)
  })
}
