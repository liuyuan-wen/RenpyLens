// Build offline plugin docs and a standalone authoring kit; never builds an executable.
import { readdir, readFile, mkdir, writeFile, unlink, rmdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Marked, Renderer } from 'marked';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const destination = path.join(root, 'assets/plugin_development');
const checking = process.argv.includes('--check');
const outputs = new Map();
const ignored = new Set(['node_modules', '__pycache__', '.git', 'build', 'dist', 'target', '.venv']);
const toolExamples = new Map([
  ['renpylens-tools.renpy', 'renpy-tools'],
  ['renpylens-tools.rpgmaker', 'rpgmaker-tools'],
]);
const catalogues = ['plugin-examples.md', 'plugin-examples.zh-CN.md'];
const docs = [...catalogues, 'plugin-sdk-guide.md', 'plugin-sdk-guide.zh-CN.md', 'plugin-quickstart.md', 'plugin-quickstart.zh-CN.md', 'plugin-api-reference.md', 'plugin-api-reference.zh-CN.md', 'plugin-ui.md', 'plugin-protocol.md', 'plugin-licensing.md', 'plugin-native.md', 'plugin-native.zh-CN.md'];
const exampleLink = /^\.\.\/assets\/plugin_examples\/([a-z0-9-]+)\/?$/;
const examples = new Set();
const escape = value => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const put = (name, content) => outputs.set(name, Buffer.isBuffer(content) ? content : Buffer.from(content));
async function files(directory) {
  const result = [];
  for (const entry of (await readdir(directory, { withFileTypes: true })).sort((a,b) => a.name.localeCompare(b.name, 'en'))) {
    if (ignored.has(entry.name) || entry.name.includes('.sync-conflict-') || /\.(?:egg-info|pyc|pyo|tsbuildinfo)$/.test(entry.name)) continue;
    const name = path.join(directory, entry.name);
    if (entry.isDirectory()) result.push(...await files(name));
    else if (entry.isFile()) result.push(name);
  }
  return result;
}
async function copy(source, target, excluded = []) {
  for (const file of await files(path.join(root, source))) {
    const relative = path.relative(path.join(root, source), file).split(path.sep).join('/');
    if (excluded.includes(relative.split('/')[0])) continue;
    put(target + '/' + relative, await readFile(file));
  }
}

function exampleLinks(value) {
  for (const [id, example] of toolExamples) {
    value = value.replaceAll('../plugins/' + id, '../plugins/' + example);
  }
  return value.replaceAll('../protocol/public-services.json', '../protocol/services.json')
    .replaceAll('../protocol/public-plugin.json', '../protocol/plugin.json');
}

const css = `:root{color-scheme:light dark;font:16px/1.75 system-ui,sans-serif;background:#f6f7fb;color:#242938}*{box-sizing:border-box}body{margin:0}a{color:#5653c7;text-underline-offset:.2em}header{display:flex;flex-wrap:wrap;gap:8px 22px;padding:18px 28px;border-bottom:1px solid #dddfea;background:white}header a{white-space:nowrap}article{max-width:920px;margin:auto;padding:28px 36px 80px}h1,h2,h3{line-height:1.4;scroll-margin-top:24px}h1{font-size:2rem}h2{margin-top:2.4em;border-bottom:1px solid #d8dbe8;padding-bottom:8px}pre{overflow:auto;padding:18px;border:1px solid #d8dbe8;border-radius:8px;background:#eceef7}code{font: .9em/1.6 ui-monospace,Consolas,monospace}p code,li code,td code{background:#e9eaf5;padding:2px 4px;border-radius:3px}table{border-collapse:collapse;width:100%;display:block;overflow:auto}th,td{border:1px solid #d8dbe8;padding:9px 13px;text-align:left}nav.contents{background:#eceef7;padding:18px 24px;border-radius:8px}nav.contents ul{columns:2;margin-bottom:0;padding-left:20px}blockquote{border-left:3px solid #7069dd;margin-left:0;padding-left:20px}img{max-width:100%}@media(max-width:650px){article{padding:20px}nav.contents ul{columns:1}header{padding:16px}}@media(prefers-color-scheme:dark){:root{background:#191c25;color:#e5e7f2}a{color:#b5adff}header{background:#222633;border-color:#383e50}h2,th,td,pre{border-color:#383e50}pre,nav.contents,p code,li code,td code{background:#252a3b}}`;
const kitIndexFile = chinese => chinese ? 'index.html' : 'index.en.html';

function documentHtml(title, content, chinese, navigation) {
  return `<!doctype html>\n<html lang="${chinese ? 'zh-CN' : 'en'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:"><title>${escape(title)}</title><style>${css}</style></head><body><header>${navigation}</header><article>${content}</article></body></html>\n`;
}

function html(title, content, chinese = false, prefix = '') {
  const kitRoot = prefix ? prefix.replace(/docs\/$/, '') : '../';
  const navigation = `<a href="${prefix}plugin-sdk-guide.zh-CN.html">中文指南</a><a href="${prefix}plugin-sdk-guide.html">English guide</a><a href="${prefix}plugin-ui.html">UI SDK</a><a href="${kitRoot}${kitIndexFile(chinese)}">${chinese ? '开发资料目录' : 'Development kit'}</a>`;
  return documentHtml(title, content, chinese, navigation);
}
for (const name of docs) {
  const markdown = await readFile(path.join(root, 'docs', name), 'utf8');
  put('docs/' + name, exampleLinks(markdown.replaceAll('../assets/plugin_examples', '../examples')));
  const headings = [];
  const linkedExamples = new Set();
  const renderer = new Renderer();
  let index = 0;
  renderer.heading = function({ tokens, depth }) {
    const title = this.parser.parseInline(tokens), id = 'section-' + ++index;
    if (depth === 2) headings.push({ title, id });
    return `<h${depth} id="${id}">${title}</h${depth}>\n`;
  };
  const parser = new Marked({ renderer, walkTokens(token) {
    if (token.type !== 'link') return;
    token.href = exampleLinks(token.href);
    if (token.href.startsWith('../assets/plugin_examples')) {
      const id = token.href.match(exampleLink)?.[1];
      if (!id || (name !== catalogues[0] && !examples.has(id))) {
        throw new Error(`Example link in ${name} is missing from the catalogue: ${token.href}`);
      }
      linkedExamples.add(id);
      token.href = `../examples/${id}/index.html`;
    } else if (token.href.startsWith('../plugins/') && token.href.endsWith('/')) {
      token.href += 'index.html';
    } else if (docs.includes(token.href.split('#', 1)[0])) {
      token.href = token.href.replace(/\.md(?=#|$)/, '.html');
    }
  }});
  let content = parser.parse(markdown);
  if (name === catalogues[0]) {
    for (const id of linkedExamples) examples.add(id);
  } else if (name === catalogues[1] && linkedExamples.size !== examples.size) {
    throw new Error('The Chinese and English example catalogues must cover the same examples.');
  }
  const chinese = name.includes('zh-CN');
  if (headings.length > 1) {
    const contents = `<nav class="contents" aria-label="${chinese ? '目录' : 'Contents'}"><strong>${chinese ? '目录' : 'Contents'}</strong><ul>${headings.map(row => `<li><a href="#${row.id}">${row.title}</a></li>`).join('')}</ul></nav>`;
    content = content.replace(/<h2\b/, heading => contents + heading);
  }
  const title = markdown.match(/^# (.+)$/m)?.[1] ?? name.replace(/\.md$/, '');
  put('docs/' + name.replace(/\.md$/, '.html'), html(title, content, chinese));
}
put('skills/renpylens-plugin-development/SKILL.md', await readFile(path.join(root, 'docs/skills/renpylens-plugin-development/SKILL.md')));
put('skills/renpylens/SKILL.md', await readFile(path.join(root, 'docs/skills/renpylens/SKILL.md')));
const agentProtocol = await readFile(path.join(root, 'protocol/agent-tools.json'));
put('protocol/agent-tools.json', agentProtocol);
put('python-sdk/agent-tools.json', agentProtocol);
const sdkSource = path.join(root, 'src/renpylens_sdk');
const sdkFiles = [
  'mcp_server.py', 'development_session.py',
  'agent_client.py', 'agent_cli.py', 'authoring.py', 'authoring_manifest.json', 'cli.py', 'test_worker.py', 'scenarios.py', 'packaging.py',
  '__init__.py', '__main__.py', 'aliases.py', 'authoring_services.py', 'authoring_types.py', 'batch.py', 'capabilities.json',
  'client.py', 'clients.py', 'codegen.py', 'contracts.py', 'developer.py', 'development.py',
  'diagnostics.py', 'entities.py', 'errors.py', 'fes.py', 'fes_capture.py', 'game_extensions.py',
  'game_plugin.py', 'http.py', 'interface_text.py', 'json_chunks.py', 'LICENSE', 'LICENSE-PLUGIN-EXCEPTION.md',
  'model_probe.py', 'names.py', 'ocr.py', 'paths.py', 'ports.py', 'py.typed', 'recognition.py',
  'renpy_source.py', 'repository.py', 'results.py', 'rgss3_text.py', 'rpc.py', 'script_expression.py',
  'script_resources.py', 'snapshots.py', 'sse.py', 'standard_ui.py', 'storage.py', 'story.py', 'testing.py',
  'translation_quality.py', 'translation_types.py', 'typography.py', 'ui.py', 'versions.py',
];
for (const name of sdkFiles) put('python-sdk/' + name, await readFile(path.join(sdkSource, name)));
await copy('src/renpylens_sdk/templates', 'python-sdk/templates');
put('python-sdk/services_generated.py', 'from .authoring_services import CATALOG, DEFINITIONS, EVENTS, SERVICES\n');
put('python-sdk/types_generated.py', await readFile(path.join(sdkSource, 'authoring_types.py')));
put('python-sdk/manifest_schema.json', await readFile(path.join(root, 'protocol/public-plugin.json')));
put('python-sdk/pyproject.toml', await readFile(path.join(root, 'scripts/plugin_sdk_pyproject.toml')));
for (const name of ['ui', 'web-sdk', 'game-tools-ui']) await copy('packages/' + name, 'packages/' + name);
for (const [id, name] of toolExamples) {
  const source = 'plugins/' + id;
  await copy(source, 'plugins/' + name, ['ui']);
  const readme = await readFile(path.join(root,source,'README.md'),'utf8');
  put('plugins/'+name+'/index.html', html(name, new Marked().parse(readme)+'<p><a href="plugin.json">plugin.json</a> · <a href="plugin.py">plugin.py</a> · <a href="game/">game/</a> · <a href="frontend/">frontend/</a></p>',false,'../../docs/'));
}
for (const [source, target] of [['public-services.json', 'services.json'], ['public-plugin.json', 'plugin.json'], ['plugin-ui.json', 'plugin-ui.json']]) {
  put('protocol/' + target, await readFile(path.join(root, 'protocol', source)));
}
for (const [source, target] of [['scripts/build_author_native_plugin.py','tools/build_native_plugins.py'], ['requirements-native-build.txt','tools/requirements-native-build.txt']]) {
  put(target, await readFile(path.join(root, source)));
}
put('assets/fonts/catalog.json', await readFile(path.join(root, 'assets/fonts/catalog.json')));
await copy('assets/fonts/licenses', 'assets/fonts/licenses');
put('LICENSE', await readFile(path.join(root, 'LICENSE')));
put('LICENSE-PLUGIN-EXCEPTION.md', await readFile(path.join(root, 'LICENSE-PLUGIN-EXCEPTION.md')));
put('assets/licenses/RenpyLens-Official-Plugins.txt', await readFile(path.join(root, 'assets/licenses/RenpyLens-Official-Plugins.txt')));
put('pnpm-workspace.yaml', 'packages:\n  - packages/*\n  - examples/react-panel/frontend\n  - plugins/*/frontend\nallowBuilds:\n  esbuild: true\n');
put('package.json', JSON.stringify({name:'renpylens-plugin-development',private:true,packageManager:'pnpm@11.25.0'},null,2)+'\n');
for (const name of examples) {
  const source = 'assets/plugin_examples/' + name;
  await copy(source, 'examples/' + name);
  const readme = await readFile(path.join(root, source, 'README.md'), 'utf8');
  put('examples/'+name+'/index.html',html(name,new Marked().parse(readme)+'<p><a href="plugin.json">plugin.json</a> · <a href="plugin.py">plugin.py</a></p>',false,'../../docs/'));
}
for (const file of await files(path.join(root, 'assets/plugin_examples'))) {
  if (path.basename(file) === 'services.ts' && path.basename(path.dirname(file)) === 'vendor' &&
      !(await readFile(file)).equals(outputs.get('packages/web-sdk/services.ts'))) {
    throw new Error(`Outdated example Web SDK: ${path.relative(root, file)}. Run python -B scripts/sync_plugin_sdk.py first.`);
  }
}
put('examples/index.html', html('Plugin examples', '<h1>插件开发示例 / Plugin examples</h1><p><a href="../docs/plugin-examples.zh-CN.html" lang="zh-CN">中文</a> · <a href="../docs/plugin-examples.html" lang="en">English</a></p>', false, '../docs/'));
for (const chinese of [true, false]) {
  const suffix = chinese ? '.zh-CN' : '';
  const title = chinese ? 'RenpyLens 插件开发资料' : 'RenpyLens Plugin Development Kit';
  const navigation = `<a href="${kitIndexFile(!chinese)}" lang="${chinese ? 'en' : 'zh-CN'}">${chinese ? 'English' : '简体中文'}</a>`;
  const content = `
    <h1>${title}</h1>
    <p><a href="docs/plugin-sdk-guide${suffix}.html">${chinese ? '开始开发' : 'Start developing'}</a></p>
    <p>${chinese ? '可将整个目录复制到自己的工作目录。' : 'You can copy this entire directory into your workspace.'}</p>
    <ul>
      <li><code>python-sdk/</code> — ${chinese ? '独立 Python SDK，使用' : 'Standalone Python SDK. Install with'} <code>python -m pip install ./python-sdk</code></li>
      <li><a href="docs/plugin-examples${suffix}.html"><code>examples/</code></a> — ${chinese ? '可修改的示例' : 'Examples you can modify'}</li>
      <li><a href="plugins/renpy-tools/index.html">${chinese ? 'Ren’Py 工具源码' : 'Ren’Py tools source'}</a> · <a href="plugins/rpgmaker-tools/index.html">${chinese ? 'RPGM 工具源码' : 'RPGM tools source'}</a></li>
      <li><code>packages/</code> — ${chinese ? '公共 Web SDK 和 UI。React 示例在此工作区内安装依赖。' : 'Shared Web SDK and UI. Install dependencies for the React example in this workspace.'}</li>
      <li><code>protocol/</code> — ${chinese ? '清单、UI、服务与事件的完整定义' : 'Manifest, UI, service and event definitions'}</li>
      <li><code>docs/</code> — ${chinese ? '离线 HTML 及 Markdown 原文' : 'Offline HTML and Markdown source'}</li>
    </ul>`;
  put(kitIndexFile(chinese), documentHtml(title, content, chinese, navigation));
}

const manifest = path.join(destination, 'files.json');
let previous = [];
try { previous = JSON.parse(await readFile(manifest,'utf8')); } catch (error) { if (error.code !== 'ENOENT') throw error; }
for (const [name, content] of outputs) {
  if (previous.includes(name)) continue;
  try {
    const existing = await readFile(path.join(destination, name));
    if (!existing.equals(content)) throw new Error('Unmanaged development resource conflict: ' + name);
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
}
if (!checking) await mkdir(destination, {recursive:true});
for (const [name, content] of outputs) {
  const file = path.join(destination, name);
  if (checking) {
    let actual;
    try { actual = await readFile(file); } catch { throw new Error('Missing development resource: ' + name); }
    if (!actual.equals(content)) throw new Error('Outdated development resource: ' + name + '. Run pnpm docs:plugins.');
  } else {
    await mkdir(path.dirname(file), {recursive:true});
    await writeFile(file, content);
  }
}
// Only generated files listed by the previous manifest may be removed.
for (const name of previous.filter(name => !outputs.has(name))) {
  if (checking) throw new Error('Stale development resource: ' + name);
  const file = path.resolve(destination,name);
  if (!file.startsWith(destination + path.sep)) continue;
  await unlink(file).catch(error => { if (error.code !== 'ENOENT') throw error; });
  for (let dir = path.dirname(file); dir !== destination; dir = path.dirname(dir)) {
    try { await rmdir(dir); }
    catch (error) {
      if (error.code === 'ENOENT') continue;
      if (error.code === 'ENOTEMPTY') break;
      throw error;
    }
  }
}
if (!checking) await writeFile(manifest, JSON.stringify([...outputs.keys()].sort(),null,2)+'\n');
console.log(`Offline plugin documentation and development resources ${checking ? 'verified' : 'updated'} (${outputs.size} files).`);
