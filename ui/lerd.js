'use strict';
// Minimal client for Lerd's sandboxed dashboard API.
window.lerd = (() => {
  const calls = new Map();
  let sequence = 0;
  addEventListener('message', event => {
    const reply = event.data;
    if (event.source !== parent || reply?.type !== 'lerd:api:result') return;
    const call = calls.get(reply.id);
    if (!call) return;
    clearTimeout(call.timeout);
    calls.delete(reply.id);
    if (reply.status >= 400) call.reject(new Error(reply.body));
    else call.resolve(reply.body);
  });
  const api = (path, {method = 'GET', body} = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    const timeout = setTimeout(() => {
      calls.delete(id);
      reject(new Error('Lerd API timeout'));
    }, 130000);
    calls.set(id, {resolve, reject, timeout});
    parent.postMessage({type:'lerd:api', path, method, body, id}, '*');
  });
  return {api};
})();
