// 负向用例运行器：4 个 fixture 每个都必须被校验器拒绝（退出码 1），且错误信息命中预期关键词
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = path.dirname(fileURLToPath(import.meta.url));
const validator = path.join(dir, '..', 'validate.mjs');

const cases = [
  { file: 'bad-transition.json',      expect: ['非法流转', 'pending', 'closed'] },
  { file: 'missing-specversion.json', expect: ['specVersion'] },
  { file: 'unrecognizable.json',      expect: ['无法识别'] },
  { file: 'old-chinese-enum.json',    expect: ['非法流转'] },
  { file: 'fake-green-assessment.json', expect: ['假绿判据'] },
];

let fail = 0;
for (const c of cases) {
  const f = path.join(dir, c.file);
  let code = 0, output = '';
  try {
    output = execFileSync('node', [validator, f], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (e) {
    code = e.status ?? 1;
    output = (e.stdout || '') + (e.stderr || '');
  }
  const missing = c.expect.filter(k => !output.includes(k));
  if (code !== 1 || missing.length) {
    fail++;
    console.log(`❌ ${c.file}: 退出码=${code}${missing.length ? `，未命中关键词: ${missing.join('/')}` : ''}`);
    console.log('   输出片段:', output.slice(0, 300).replace(/\n/g, ' | '));
  } else {
    console.log(`✅ ${c.file}: 正确拒绝（退出码 1，命中 ${c.expect.join('/')}）`);
  }
}
console.log(fail ? `\n${fail} 个负向用例未达预期` : '\n全部负向用例通过');
process.exit(fail ? 1 : 0);
