import test from 'node:test'
import assert from 'node:assert/strict'
import { checkConstructionTasks, constructionTaskLabel, constructionTaskPlans, tasksAtWorkpoint } from '../src/utils/constructionTaskChoices.ts'
const task = (id: string, project_id = 'A', workpoint_id = 'WP') => ({ id, project_id, workpoint_id, process_code: 'DRAIN', process_name: '排水施工', unit: 'm', status: 'open', plans: [] }) as any
test('cross-project rows invalidate entire candidate read', () => { assert.throws(() => checkConstructionTasks([task('1'), task('2', 'B')], 'A'), /当前项目/) })
test('duplicate ids and malformed responses are not candidates', () => { for (const items of [[task('1'), task('1')], [{ ...task('1'), id: '' }], [{ ...task('1'), workpoint_id: null }], null]) assert.throws(() => checkConstructionTasks(items as any, 'A')) })
test('same-workpoint choices retain multiple tasks without picking one', () => { const items = [task('1'), task('2'), task('3', 'A', 'OTHER')]; assert.deepEqual(tasksAtWorkpoint(items, 'WP').map(t => t.id), ['1', '2']); assert.equal(tasksAtWorkpoint(items, ''), items) })
test('unknown workpoint stays empty instead of choosing elsewhere', () => { assert.deepEqual(tasksAtWorkpoint([task('1')], 'UNKNOWN'), []) })
test('task and P6 labels use supplied names without inventing mapping', () => { const t = { ...task('1'), plans: [{ task_code: 'P6-A', task_name: 'Drain' }, { task_code: 'P6-B', task_name: null }] }; assert.equal(constructionTaskLabel(t), 'DRAIN · 排水施工'); assert.equal(constructionTaskPlans(t), 'P6-A · Drain；P6-B'); assert.equal(constructionTaskPlans(task('2')), '') })
