import test from 'node:test'
import assert from 'node:assert/strict'
import { reportDecimal } from '../src/utils/reportValue.ts'

test('frozen decimal cents and quantity precision survive display without float conversion', () => {
  assert.equal(reportDecimal('16209604.44'), '16,209,604.44')
  assert.equal(reportDecimal('9007199254740993.01'), '9,007,199,254,740,993.01')
  assert.equal(reportDecimal('-0.0001'), '-0.0001')
  assert.equal(reportDecimal('0.00'), '0.00')
})
test('unknown or malformed report numbers never become zero', () => {
  for (const value of [null, undefined, '', 'NaN', 'Infinity', '1e9']) assert.equal(reportDecimal(value), '未知')
  assert.equal(reportDecimal(0), '0')
})
