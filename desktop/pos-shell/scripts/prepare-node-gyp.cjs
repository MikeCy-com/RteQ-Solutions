const { existsSync, readFileSync, renameSync, writeFileSync } = require("node:fs");
const { createRequire } = require("node:module");
const { join } = require("node:path");

// Backport nodejs/node-gyp#3396 until @electron/rebuild ships a compatible
// node-gyp. A production-only POS installation has no native build tools.
if (!existsSync(join(__dirname, "..", "node_modules", "electron-builder"))) {
  return;
}

const builder = createRequire(require.resolve("electron-builder/package.json"));
const packager = createRequire(builder.resolve("app-builder-lib/package.json"));
const rebuild = createRequire(packager.resolve("@electron/rebuild"));
const gyp = createRequire(rebuild.resolve("node-gyp/package.json"));
const installPath = gyp.resolve("./lib/install.js");
const source = readFileSync(installPath, "utf8");
const original = "              tar.extract({\n                strip: 1,";
const backport = "              (source) => tar.extract({\n                input: source,\n                strip: 1,";

if (gyp("./package.json").version !== "12.4.0") {
  throw new Error("Recheck the node-gyp tar 8 backport after upgrading the desktop build tools.");
}
if (!source.includes(backport)) {
  if (source.split(original).length !== 2) {
    throw new Error("The expected node-gyp header download code has changed.");
  }
  const temporary = installPath + "." + process.pid + ".tmp";
  writeFileSync(temporary, source.replace(original, backport), { flag: "wx" });
  renameSync(temporary, installPath);
}
