#!/usr/bin/env node
/**
 * Deep Research Helper (`deep_research_helper.mjs`)
 *
 * Hardens NotebookLM `--mode deep` (and `--mode fast`) research over `notebook-assistant`:
 *  1. Snapshots pre-existing `PollResearch` task IDs before `StartDeepResearch` and matches
 *     either any UUID returned in `StartDeepResearch` (`startRaw[0]`, `startRaw[1]`) OR
 *     any newly created `PollResearch` entry matching the query — preventing both ID-slot
 *     mismatches (`session_id` vs `task_id`) and collisions across multi-query rounds.
 *  2. Extracts the full synthesized Deep Research Markdown Report from `s[6][0]` on
 *     `resultType === 5` entries (30+ KB reports that upstream `notebook-assistant@0.1.4`
 *     dropped) as well as `taskInfo[3][1]`, saving local `.md` and `.json` audit files.
 *  3. Imports the synthesized Deep Research Report + discovered Web URLs in chunks of 10
 *     with automatic per-URL fallback if any single URL in a chunk fails with RPC error 9.
 */

import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

function parseArgs(argv) {
  const out = {};
  for (let i = 2; i < argv.length; i++) {
    const key = argv[i];
    if (key.startsWith("--")) {
      const next = argv[i + 1];
      if (next !== undefined && !next.startsWith("--")) {
        out[key.slice(2)] = next;
        i++;
      } else {
        out[key.slice(2)] = "true";
      }
    }
  }
  return out;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function extractLongestMarkdown(node, minLen = 120) {
  let best = "";
  const visit = (val) => {
    if (typeof val === "string") {
      const trimmed = val.trim();
      if (trimmed.length >= minLen && !/^https?:\/\/\S+$/i.test(trimmed) && trimmed.length > best.length) {
        best = trimmed;
      }
      return;
    }
    if (Array.isArray(val)) {
      for (const item of val) visit(item);
    }
  };
  visit(node);
  return best;
}

function unwrapPollEntries(pollRaw) {
  let entries = Array.isArray(pollRaw) ? pollRaw : [];
  if (entries.length > 0 && Array.isArray(entries[0]) && entries[0].length > 0 && Array.isArray(entries[0][0])) {
    entries = entries[0];
  }
  return entries.filter((item) => Array.isArray(item) && typeof item[0] === "string" && Array.isArray(item[1]));
}

function parseTaskEntry(entry) {
  const taskId = entry[0];
  const info = entry[1];
  if (typeof taskId !== "string" || !Array.isArray(info)) return null;

  const queryInfo = Array.isArray(info[1]) ? info[1] : null;
  const modeCode = info[2];
  const payload = Array.isArray(info[3]) ? info[3] : [];
  const statusCode = info[4];

  const query = queryInfo && typeof queryInfo[0] === "string" ? queryInfo[0] : "";
  const sourceType = queryInfo && queryInfo[1] === 2 ? "drive" : "web";
  const rawSources = Array.isArray(payload[0]) ? payload[0] : [];
  let summary = typeof payload[1] === "string" ? payload[1].trim() : "";

  const sources = [];
  let reportTitle = "Deep Research Report";

  for (let idx = 0; idx < rawSources.length; idx++) {
    const s = rawSources[idx];
    if (!Array.isArray(s) || s.length < 2) continue;

    if (s[0] === null && typeof s[1] === "string") {
      const rType = typeof s[3] === "number" ? s[3] : 5;
      if (s[1].trim()) reportTitle = s[1].trim();

      // NotebookLM Deep Research stores the full synthesized Markdown report at s[6][0]
      let reportMd = "";
      if (Array.isArray(s[6]) && typeof s[6][0] === "string" && s[6][0].trim()) {
        reportMd = s[6][0].trim();
      } else {
        reportMd = extractLongestMarkdown(s.slice(2), 120);
      }
      if (reportMd && reportMd.length > summary.length) {
        summary = reportMd;
      }

      sources.push({
        index: idx,
        url: "",
        title: s[1],
        description: reportMd ? reportMd.slice(0, 300) : "",
        resultType: rType,
      });
    } else {
      const url = typeof s[0] === "string" ? s[0].trim() : "";
      const title = typeof s[1] === "string" && s[1].trim() ? s[1].trim() : "Untitled";
      const description = typeof s[2] === "string" ? s[2] : "";
      const rType = typeof s[3] === "number" ? s[3] : 1;
      sources.push({
        index: idx,
        url,
        title,
        description,
        resultType: rType,
      });
    }
  }

  if (!summary) {
    const fallbackMd = extractLongestMarkdown(payload.slice(1), 120);
    if (fallbackMd) summary = fallbackMd;
  }

  const isCompleted = statusCode === 2 || statusCode === 6;
  return {
    taskId,
    statusCode,
    status: isCompleted ? "completed" : "in_progress",
    mode: modeCode === 5 ? "deep" : "fast",
    query,
    sourceType,
    reportTitle,
    summary,
    sources,
    webSourceCount: sources.filter((x) => /^https?:\/\//i.test(x.url)).length,
    sourceCount: sources.length,
  };
}

async function main() {
  const args = parseArgs(process.argv);
  const {
    distDir,
    notebook,
    query,
    mode = "deep",
    source = "web",
    autoImport = "true",
    includeSummary = "true",
    reuseCompleted = "true",
    chunkSize = "10",
    maxSources = "35",
    jsonOut = "",
    reportOut = "",
    account = "0",
    timeoutMs = "600000",
  } = args;

  if (!distDir || !notebook || !query) {
    throw new Error("Missing required arguments: --distDir --notebook --query");
  }

  const targetMode = mode.toLowerCase() === "deep" ? "deep" : "fast";
  const isDeep = targetMode === "deep";
  const isWeb = source.toLowerCase() !== "drive";
  if (isDeep && !isWeb) {
    throw new Error("Deep Research only supports --source web.");
  }

  const clientMod = await import(pathToFileURL(path.join(distDir, "client.js")).href);
  const batchMod = await import(pathToFileURL(path.join(distDir, "protocol", "batchexecute.js")).href);

  const acctIdx = Number.parseInt(account, 10) || 0;
  const client = new clientMod.NotebookAssistantClient(acctIdx);
  const nbId = client.resolveNotebookId(notebook);

  async function pollEntries() {
    const raw = await client.withAutoRecovery(
      (wiz) =>
        batchMod.callNotebookRpc(client.http, wiz, client.schemaRegistry, "PollResearch", [null, null, nbId], {
          sourcePath: `/notebook/${nbId}`,
        }),
      { idempotent: true }
    );
    return unwrapPollEntries(raw);
  }

  const startTime = Date.now();
  const initialEntries = await pollEntries().catch(() => []);
  const preExistingTaskIds = new Set(initialEntries.map((e) => e[0]));
  const normQuery = query.trim().toLowerCase();

  let parsedTask = null;
  let reportId = null;

  // Check if an identical completed research task already exists on this notebook (e.g. --resume-dir)
  if (reuseCompleted.toLowerCase() === "true") {
    for (const entry of initialEntries) {
      const candidate = parseTaskEntry(entry);
      if (
        candidate &&
        candidate.status === "completed" &&
        candidate.mode === targetMode &&
        candidate.query.trim().toLowerCase() === normQuery
      ) {
        parsedTask = candidate;
        console.error(
          `  [DeepResearch] Found completed ${targetMode} research taskId=${candidate.taskId} for query (${candidate.webSourceCount} web sources, report=${candidate.summary.length} chars)`
        );
        break;
      }
    }
  }

  if (!parsedTask) {
    const sourceCode = isWeb ? 1 : 2;
    const rpcName = isDeep ? "StartDeepResearch" : "StartFastResearch";
    const startParams = isDeep
      ? [null, [1], [query, sourceCode], 5, nbId]
      : [[query, sourceCode], null, 1, nbId];

    const startRaw = await client.withAutoRecovery(
      (wiz) =>
        batchMod.callNotebookRpc(client.http, wiz, client.schemaRegistry, rpcName, startParams, {
          sourcePath: `/notebook/${nbId}`,
        }),
      { idempotent: false }
    );

    if (!Array.isArray(startRaw) || typeof startRaw[0] !== "string" || !startRaw[0]) {
      throw new Error(`${rpcName} did not return a valid response: ${JSON.stringify(startRaw)}`);
    }

    const candidateIds = new Set(startRaw.filter((x) => typeof x === "string" && x.length > 0));
    reportId = typeof startRaw[1] === "string" ? startRaw[1] : null;
    console.error(
      `  [DeepResearch] Started ${targetMode} research (rpcIds=${Array.from(candidateIds).join(", ")})`
    );

    const deadline = startTime + (Number.parseInt(timeoutMs, 10) || 600000);
    let pollCount = 0;

    while (Date.now() < deadline) {
      await sleep(5000);
      pollCount++;

      const entries = await pollEntries();
      let matchedEntry = entries.find((item) => candidateIds.has(item[0]));
      if (!matchedEntry) {
        matchedEntry = entries.find((item) => {
          if (preExistingTaskIds.has(item[0])) return false;
          const p = parseTaskEntry(item);
          return p && p.query.trim().toLowerCase() === normQuery;
        });
      }
      if (!matchedEntry) {
        matchedEntry = entries.find((item) => !preExistingTaskIds.has(item[0]));
      }

      if (matchedEntry) {
        parsedTask = parseTaskEntry(matchedEntry);
        if (parsedTask && pollCount % 3 === 0) {
          const elapsedSec = Math.round((Date.now() - startTime) / 1000);
          console.error(
            `  [DeepResearch] ${elapsedSec}s elapsed — taskId=${parsedTask.taskId} status=${parsedTask.status} (code=${parsedTask.statusCode}), discovered=${parsedTask.webSourceCount} web sources`
          );
        }
        if (parsedTask && parsedTask.status === "completed") {
          break;
        }
      }
    }
  }

  if (!parsedTask || parsedTask.status !== "completed") {
    throw new Error(
      `Timed out waiting for ${targetMode} research after ${Math.round((Date.now() - startTime) / 1000)}s.`
    );
  }

  const taskId = parsedTask.taskId;
  const elapsedSeconds = Math.round((Date.now() - startTime) / 1000);
  console.error(
    `  [DeepResearch] Completed (${elapsedSeconds}s) — taskId=${taskId}, webSources=${parsedTask.webSourceCount}, reportChars=${parsedTask.summary.length}`
  );

  if (reportOut && parsedTask.summary) {
    await fs.mkdir(path.dirname(reportOut), { recursive: true });
    const mdDoc = `# ${parsedTask.reportTitle}\n\n- **Query**: ${query}\n- **Mode**: \`${parsedTask.mode}\`\n- **Task ID**: \`${taskId}\`\n- **Discovered Web Sources**: ${parsedTask.webSourceCount}\n\n---\n\n${parsedTask.summary}\n`;
    await fs.writeFile(reportOut, mdDoc, "utf-8");
  }

  const importedSources = [];
  let summaryImported = false;
  let skippedUrls = 0;

  const doImport = autoImport.toLowerCase() === "true";
  const wantSummary = includeSummary.toLowerCase() === "true";
  const batchSize = Math.max(1, Number.parseInt(chunkSize, 10) || 10);
  const maxUrlCap = Math.max(1, Number.parseInt(maxSources, 10) || 35);

  async function callImportRpc(wireEntries) {
    const res = await client.withAutoRecovery(
      (wiz) =>
        batchMod.callNotebookRpc(
          client.http,
          wiz,
          client.schemaRegistry,
          "ImportResearch",
          [null, [1], taskId, nbId, wireEntries],
          { sourcePath: `/notebook/${nbId}`, timeoutMs: 120000 }
        ),
      { idempotent: false }
    );
    const out = [];
    if (Array.isArray(res)) {
      const list = res.length > 0 && Array.isArray(res[0]) && res[0].length > 0 && Array.isArray(res[0][0]) ? res[0] : res;
      for (const item of list) {
        if (!Array.isArray(item) || item.length < 2) continue;
        const id = Array.isArray(item[0]) ? item[0][0] : item[0];
        if (typeof id === "string" && id) {
          out.push({ id, title: typeof item[1] === "string" && item[1] ? item[1] : "Untitled" });
        }
      }
    }
    return out;
  }

  if (doImport) {
    // 1. Import synthesized Deep Research Markdown report as a first-class notebook source
    if (wantSummary && parsedTask.summary) {
      const summaryTitle = parsedTask.reportTitle || `Deep Research Report: ${query.slice(0, 60)}`;
      try {
        const repWire = [[null, [summaryTitle, parsedTask.summary], null, 2, null, null, null, null, null, null, 2]];
        const repImp = await callImportRpc(repWire);
        importedSources.push(...repImp);
        summaryImported = true;
      } catch {
        try {
          const added = await client.addTextSource(nbId, summaryTitle, parsedTask.summary);
          if (added?.sourceId) {
            importedSources.push({ id: added.sourceId, title: summaryTitle });
            summaryImported = true;
          }
        } catch {
          // non-fatal
        }
      }
    }

    // 2. Deduplicate against existing URLs/titles in notebook & import in resilient chunks of 10
    const nbBefore = await client.getNotebook(nbId);
    const existingTitles = new Set((nbBefore.sources || []).map((s) => (s.title || "").trim().toLowerCase()));

    const validWebSources = parsedTask.sources
      .filter((s) => /^https?:\/\//i.test(s.url) && !existingTitles.has((s.title || "").trim().toLowerCase()))
      .slice(0, maxUrlCap);

    for (let i = 0; i < validWebSources.length; i += batchSize) {
      const chunk = validWebSources.slice(i, i + batchSize);
      const wireChunk = chunk.map((s) => [
        null,
        null,
        [s.url, s.title || "Untitled"],
        null,
        null,
        null,
        null,
        null,
        null,
        null,
        2,
      ]);

      try {
        const imp = await callImportRpc(wireChunk);
        importedSources.push(...imp);
      } catch (chunkErr) {
        console.error(
          `  [DeepResearch] Chunk ${Math.floor(i / batchSize) + 1} hit error (${chunkErr?.message || chunkErr}); retrying healthy URLs individually...`
        );
        for (const s of chunk) {
          try {
            const singleImp = await callImportRpc([
              [null, null, [s.url, s.title || "Untitled"], null, null, null, null, null, null, null, 2],
            ]);
            importedSources.push(...singleImp);
          } catch {
            skippedUrls++;
          }
        }
      }
    }
  }

  const nbAfter = await client.getNotebook(nbId);
  const finalPayload = {
    notebookId: nbId,
    taskId,
    reportId,
    mode: parsedTask.mode,
    status: parsedTask.status,
    elapsedSeconds,
    query,
    reportTitle: parsedTask.reportTitle,
    summaryChars: parsedTask.summary.length,
    summaryImported,
    discoveredSourceCount: parsedTask.sourceCount,
    discoveredWebSourceCount: parsedTask.webSourceCount,
    importedCount: importedSources.length,
    skippedUrls,
    notebookTotalSources: (nbAfter.sources || []).length,
    importedSources,
    sources: parsedTask.sources,
    summary: parsedTask.summary,
  };

  if (jsonOut) {
    await fs.mkdir(path.dirname(jsonOut), { recursive: true });
    await fs.writeFile(jsonOut, JSON.stringify(finalPayload, null, 2), "utf-8");
  }

  console.log(JSON.stringify(finalPayload));
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
