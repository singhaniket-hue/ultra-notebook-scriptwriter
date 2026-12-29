#!/usr/bin/env node
/**
 * Studio Report Helper (`studio_report_helper.mjs`)
 *
 * Workaround for `notebook-assistant@0.1.4` putting `ReportOptions` in proto slot 6
 * (AudioOptions) instead of slot 7 in `R7cb6c` (`StudioGenerate`), which causes error code 3.
 * Uses the user's installed `notebook-assistant` client & authenticated profile directly.
 */

import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

function parseArgs(argv) {
  const out = {};
  for (let i = 2; i < argv.length; i++) {
    const key = argv[i];
    if (key.startsWith("--")) {
      out[key.slice(2)] = argv[i + 1];
      i++;
    }
  }
  return out;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const args = parseArgs(process.argv);
  const {
    distDir,
    notebook,
    title,
    description,
    prompt,
    output,
    language = "en",
    account = "0",
    timeoutMs = "420000",
  } = args;

  if (!distDir || !notebook || !title || !prompt || !output) {
    throw new Error("Missing required arguments: --distDir --notebook --title --prompt --output");
  }

  const clientMod = await import(pathToFileURL(path.join(distDir, "client.js")).href);
  const batchMod = await import(pathToFileURL(path.join(distDir, "protocol", "batchexecute.js")).href);

  const acctIdx = Number.parseInt(account, 10) || 0;
  const client = new clientMod.NotebookAssistantClient(acctIdx);
  const nbId = client.resolveNotebookId(notebook);
  const nbDetail = await client.getNotebook(nbId);
  const sourceIds = (nbDetail.sources || []).map((s) => s.id).filter(Boolean);

  if (sourceIds.length === 0) {
    throw new Error(`Notebook ${nbId} has 0 sources; cannot generate report.`);
  }

  const sourceIdsTriple = sourceIds.map((id) => [[id]]);
  const sourceIdsDouble = sourceIds.map((id) => [id]);

  // Google NotebookLM R7cb6c proto layout for ArtifactTypeCode.REPORT (2):
  // slot 7 holds [null, [title, description, null, sourceIdsDouble, language, prompt, null, true]]
  const rpcParams = [
    [2],
    nbId,
    [
      null,
      null,
      2,
      sourceIdsTriple,
      null,
      null,
      null,
      [
        null,
        [
          title,
          description || "",
          null,
          sourceIdsDouble,
          language,
          prompt,
          null,
          true,
        ],
      ],
    ],
  ];

  const genRes = await client.withAutoRecovery(
    (wiz) =>
      batchMod.callNotebookRpc(
        client.http,
        wiz,
        client.schemaRegistry,
        "StudioGenerate",
        rpcParams,
        { sourcePath: `/notebook/${nbId}` }
      ),
    { idempotent: false }
  );

  const first = Array.isArray(genRes) ? genRes[0] : null;
  const artifactId = Array.isArray(first) && typeof first[0] === "string" ? first[0] : null;
  if (!artifactId) {
    throw new Error(`StudioGenerate did not return an artifactId: ${JSON.stringify(genRes)}`);
  }

  const deadline = Date.now() + (Number.parseInt(timeoutMs, 10) || 420000);
  while (Date.now() < deadline) {
    await sleep(4000);
    const items = await client.pollStudioStatus(nbId);
    const found = items.find((x) => x.artifactId === artifactId);
    if (found && found.status === "completed") {
      let md = found.content || "";
      if (!md) {
        const full = await client.getArtifactContent(nbId, artifactId);
        md = full.content || full.html || "";
      }
      await fs.mkdir(path.dirname(output), { recursive: true });
      await fs.writeFile(output, md, "utf-8");
      console.log(
        JSON.stringify({
          artifactId,
          notebookId: nbId,
          title: found.title || title,
          type: "report",
          status: "completed",
          localPath: output,
          bytes: Buffer.byteLength(md, "utf-8"),
        })
      );
      return;
    }
    if (found && found.status === "failed") {
      throw new Error(`Report artifact ${artifactId} failed in NotebookLM Studio.`);
    }
  }

  throw new Error(`Timed out waiting for Studio report ${artifactId}.`);
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
