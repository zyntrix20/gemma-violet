// Loads core.js (a plain browser script) into Node for the tests.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function loadCore() {
  const file = path.join(__dirname, '..', 'core.js');
  const src = fs.readFileSync(file, 'utf8');
  const mod = { exports: {} };
  vm.runInThisContext(`(function (module) {\n${src}\n})`, { filename: file })(mod);
  return mod.exports;
}

module.exports = { loadCore };
