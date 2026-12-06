const assert = require("node:assert/strict");
const { execFile } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs/promises");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { promisify } = require("node:util");
const tar = require("tar");

test("node-gyp installs streamed headers and verifies their checksum", async (t) => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), "rteq-node-headers-"));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const version = "22.12.0";
  const name = `node-v${version}`;
  const include = path.join(directory, name, "include", "node");
  await fs.mkdir(include, { recursive: true });
  await fs.writeFile(path.join(include, "node.h"), "/* desktop build fixture */");
  const filename = name + "-headers.tar.gz";
  await tar.create({ file: path.join(directory, filename), cwd: directory, gzip: true }, [name]);
  const archive = await fs.readFile(path.join(directory, filename));
  const lib = Buffer.from("desktop build fixture");
  const sha = (buffer) => createHash("sha256").update(buffer).digest("hex");
  const libraryPath = "win-x64/node.lib";
  let archiveChecksum = sha(archive);
  const server = http.createServer((request, response) => {
    const prefix = `/v${version}/`;
    switch (request.url) {
      case prefix + filename: return response.end(archive);
      case prefix + libraryPath: return response.end(lib);
      case prefix + "SHASUMS256.txt":
        return response.end(`${archiveChecksum}  ${filename}\n${sha(lib)}  ${libraryPath}\n`);
      default: response.writeHead(404); return response.end();
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  const install = (cache) => promisify(execFile)(process.execPath, [
    require.resolve("node-gyp/bin/node-gyp.js"), "install", "--arch=x64",
    "--target=" + version, "--dist-url=http://127.0.0.1:" + server.address().port,
    "--devdir=" + path.join(directory, cache),
  ], { timeout: 15000, env: { ...process.env, NO_PROXY: "127.0.0.1", no_proxy: "127.0.0.1" } });
  await install("valid");
  assert.equal(await fs.readFile(path.join(directory, "valid", version, "include", "node", "node.h"), "utf8"), "/* desktop build fixture */");
  archiveChecksum = "0".repeat(64);
  await assert.rejects(install("invalid"), (error) => /checksum.*not match/i.test(error.stderr));
});
