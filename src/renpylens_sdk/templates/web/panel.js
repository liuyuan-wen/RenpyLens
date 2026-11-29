import {host} from './vendor/index.js';
await host.followTheme();
document.querySelector('#run').onclick = async () => {
  try { await host.commands.run('run'); }
  catch (error) { document.querySelector('#status').textContent = error.message; }
};
await host.subscribe(({method,params}) => {
  if (method === 'task') document.querySelector('#status').textContent = params.message || params.state;
});
