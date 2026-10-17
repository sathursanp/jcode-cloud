#!/usr/bin/env node
// Headless Chromium screenshot for UI verification.
//
// Usage:
//   node scripts/shot.mjs <url> <out.png> [--wait <selector|text=...>] [--click <selector>]... [--full] [--timeout ms]
//
// --wait   Wait until the target is visible before the screenshot. Use a selector
//          or a Playwright text selector (e.g. text=Usage). For the dashboard, wait
//          on real content, e.g. --wait "text=Total tokens", not the "syncing" header.
// --click  Click targets in order; each click is followed by a networkidle settle.
// --full   Full-page screenshot instead of the 1440x900 viewport.
// --timeout  Per-step timeout in ms (default 30000).
//
// Every run uses a fresh, non-persistent browser context (no user data dir), so no
// tabs or chat sessions are restored.
// Browser lookup, first match wins:
//   1. SHOT_CHROME (absolute path to a chrome-headless-shell binary)
//   2. the newest chromium_headless_shell-<rev> under PLAYWRIGHT_BROWSERS_PATH or ~/.cache/ms-playwright
//   3. playwright's own default (fails with a clear message if it is not installed)
// Install the shell with: npx playwright-core install chromium-headless-shell
//
// Exit codes: 0 ok, 1 navigation/wait/click failure, 2 bad usage.

import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.join(here, '..', 'web', 'package.json'));
const { chromium } = require('playwright-core');

// Returns the headless shell binary from the newest installed revision, or undefined.
function findHeadlessShell() {
  const base = process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), '.cache', 'ms-playwright');
  let entries;
  try {
    entries = fs.readdirSync(base, { withFileTypes: true });
  } catch {
    return undefined;
  }
  const revisions = entries
    .filter((e) => e.isDirectory() && /^chromium_headless_shell-\d+$/.test(e.name))
    .map((e) => ({ dir: path.join(base, e.name), rev: Number(e.name.split('-')[1]) }))
    .sort((a, b) => b.rev - a.rev);
  for (const { dir } of revisions) {
    let platforms = [];
    try {
      platforms = fs.readdirSync(dir).filter((n) => n.startsWith('chrome-headless-shell-linux'));
    } catch {
      continue;
    }
    for (const platform of platforms) {
      const bin = path.join(dir, platform, 'chrome-headless-shell');
      if (fs.existsSync(bin)) return bin;
    }
  }
  return undefined;
}

const USAGE =
  'usage: node scripts/shot.mjs <url> <out.png> [--wait <selector|text=...>] [--click <selector>]... [--full] [--timeout ms]';

function parseArgs(argv) {
  const pos = [];
  const opts = { wait: null, clicks: [], full: false, timeout: 30000 };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--wait') opts.wait = argv[++i];
    else if (a === '--click') opts.clicks.push(argv[++i]);
    else if (a === '--full') opts.full = true;
    else if (a === '--timeout') opts.timeout = Number(argv[++i]);
    else if (a.startsWith('--')) throw new Error(`unknown flag ${a}`);
    else pos.push(a);
  }
  if (pos.length !== 2) throw new Error('need <url> and <out.png>');
  if (!(opts.timeout > 0)) throw new Error('--timeout must be a positive number');
  if (opts.wait === undefined || opts.wait === '') opts.wait = null;
  if (opts.clicks.some((c) => !c)) throw new Error('--click needs a selector');
  return { url: pos[0], out: pos[1], ...opts };
}

async function main() {
  let args;
  try {
    args = parseArgs(process.argv.slice(2));
  } catch (err) {
    console.error(`${err.message}\n${USAGE}`);
    process.exit(2);
  }

  const executablePath = process.env.SHOT_CHROME || findHeadlessShell();
  const errors = [];
  const browser = await chromium.launch({
    ...(executablePath ? { executablePath } : {}),
    headless: true,
    args: ['--no-sandbox'],
  });

  let exitCode = 0;
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    page.setDefaultTimeout(args.timeout);
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(`console: ${msg.text()}`);
    });
    page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));

    try {
      await page.goto(args.url, { waitUntil: 'networkidle', timeout: args.timeout });
    } catch (err) {
      if (err.name !== 'TimeoutError') throw err;
      // Pages with polling or streaming never go idle; settle for 'load' instead.
      await page.goto(args.url, { waitUntil: 'load', timeout: args.timeout });
    }

    if (args.wait) {
      await page.locator(args.wait).first().waitFor({ state: 'visible', timeout: args.timeout });
    }

    for (const sel of args.clicks) {
      await page.locator(sel).first().click({ timeout: args.timeout });
      await page.waitForLoadState('networkidle', { timeout: args.timeout }).catch(() => {});
    }

    await page.screenshot({ path: args.out, fullPage: args.full });
    console.log(args.out);
  } catch (err) {
    console.error(`shot failed: ${err.message.split('\n')[0]}`);
    exitCode = 1;
  } finally {
    await browser.close();
  }

  if (errors.length) {
    const shown = errors.slice(0, 10);
    console.error(`page errors: ${errors.length}`);
    for (const e of shown) console.error(`  ${e.slice(0, 300)}`);
    if (errors.length > shown.length) console.error(`  ... ${errors.length - shown.length} more`);
  }
  process.exit(exitCode);
}

main();
