#!/usr/bin/env node
/**
 * Grounded Query Helper (`query_helper.mjs`)
 *
 * Fixes a false-positive `AuthRequiredError` in `notebook-assistant@0.1.4` where
 * `queryNotebookRpc` ran `S.includes("accounts.google.com/v3/signin")` across the
 * entire raw streaming body `S` — falsely throwing "session expired" on valid HTTP 200
 * `wrb.fr` answers whenever an imported web source (such as an 18+ age-gated YouTube
 * link) contained `accounts.google.com/v3/signin` in its citation URL or snippet.
 */

import { randomUUID } from "node:crypto";
import path from "node:path";
import { pathToFileURL } from "node:url";

function parseArgs(argv) {
  const out = { sources: [] };
  for (let i = 2; i < argv.length; i++) {
    const key = argv[i];
    if (key === "--source") {
      while (i + 1 < argv.length && !argv[i + 1].startsWith("--")) {
        out.sources.push(argv[++i]);
      }
    } else if (key.startsWith("--")) {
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

async function main() {
  const args = parseArgs(process.argv);
  const {
    distDir,
    notebook,
    question,
    conversation = "",
    continueLast = "false",
    account = "0",
    timeoutMs = "300000",
  } = args;

  if (!distDir || !notebook || !question) {
    throw new Error("Missing required arguments: --distDir --notebook --question");
  }

  const clientMod = await import(pathToFileURL(path.join(distDir, "client.js")).href);
  const rpcMod = await import(pathToFileURL(path.join(distDir, "protocol", "notebook-rpc.js")).href);
  const batchMod = await import(pathToFileURL(path.join(distDir, "protocol", "batchexecute.js")).href);
  const wizMod = await import(pathToFileURL(path.join(distDir, "protocol", "wiz-bootstrap.js")).href);

  const acctIdx = Number.parseInt(account, 10) || 0;
  const client = new clientMod.NotebookAssistantClient(acctIdx);
  const nbId = client.resolveNotebookId(notebook);

  let sourceIds = Array.isArray(args.sources) ? args.sources.filter(Boolean) : [];
  if (sourceIds.length === 0) {
    const nbDetail = await client.getNotebook(nbId);
    sourceIds = (nbDetail.sources || []).map((s) => s.id).filter(Boolean);
  }

  let convId = conversation.trim();
  if (!convId && continueLast.toLowerCase() === "true") {
    const stored = client.localNotebooks.get(nbId);
    convId = stored?.lastConversationId || "";
  }
  if (!convId) {
    convId = randomUUID();
  }

  const clientCtx = [2, null, null, [1, null, null, null, null, null, null, null, null, null, [1]]];
  const reqTimeout = Number.parseInt(timeoutMs, 10) || 300000;

  const result = await client.withAutoRecovery(
    async (wiz) => {
      const innerPayload = [
        sourceIds.map((id) => [[id]]),
        question,
        null,
        clientCtx,
        convId,
        null,
        null,
        nbId,
      ];
      const outerReq = JSON.stringify([null, JSON.stringify(innerPayload)]);
      const formParts = [`f.req=${encodeURIComponent(outerReq)}`];
      if (wiz.at) {
        formParts.push(`at=${encodeURIComponent(wiz.at)}`);
      }
      const body = `${formParts.join("&")}&`;

      const reqId = Math.floor(Math.random() * 900000 + 100000);
      const params = new URLSearchParams({
        bl: wiz.buildLabel,
        hl: wiz.locale || "en",
        _reqid: String(reqId),
        rt: "c",
      });
      if (wiz.fSid) params.set("f.sid", wiz.fSid);
      if (wiz.accountIndex > 0) params.set("authuser", String(wiz.accountIndex));

      const url = `${batchMod.NOTEBOOKLM_BASE_URL}${client.schemaRegistry.getQueryPath()}?${params.toString()}`;
      const resp = await client.http.request(url, {
        method: "POST",
        headers: {
          "content-type": "application/x-www-form-urlencoded;charset=UTF-8",
          origin: batchMod.NOTEBOOKLM_BASE_URL,
          referer: `${batchMod.NOTEBOOKLM_BASE_URL}/notebook/${nbId}`,
          "x-same-domain": "1",
        },
        body,
        timeoutMs: reqTimeout,
      });

      if (resp.status === 401 || resp.status === 403) {
        await resp.body?.cancel().catch(() => {});
        resp.dispose?.();
        throw new wizMod.AuthRequiredError(`NotebookLM query rejected with HTTP ${resp.status}.`);
      }
      if (resp.status === 404 || resp.status === 400) {
        const txt = await resp.text().catch(() => "");
        throw new batchMod.ProtocolDriftError(`NotebookLM query returned HTTP ${resp.status}: ${txt.slice(0, 200)}`);
      }
      if (!resp.ok) {
        const txt = await resp.text().catch(() => "");
        throw new Error(`NotebookLM query failed with HTTP ${resp.status}: ${txt.slice(0, 200)}`);
      }

      const rawText = await resp.text();
      // Only treat as Google Sign-In HTML redirect if the body is NOT a valid wrb.fr streaming RPC payload!
      if (
        !rawText.includes("wrb.fr") &&
        (rawText.includes("accounts.google.com/ServiceLogin") || rawText.includes("accounts.google.com/v3/signin"))
      ) {
        throw new wizMod.AuthRequiredError("NotebookLM query redirected to Google Sign-In (session expired).");
      }

      const parsed = rpcMod.parseStreamingQueryResponse(rawText);
      return {
        notebookId: nbId,
        conversationId: convId,
        answer: parsed.answer,
        sourceIdsUsed: sourceIds,
        ...(parsed.citations?.length ? { citations: parsed.citations } : {}),
        ...(parsed.referencedSourceIds?.length ? { referencedSourceIds: parsed.referencedSourceIds } : {}),
      };
    },
    { idempotent: false }
  );

  await client.localNotebooks.upsert({
    notebookId: nbId,
    lastConversationId: result.conversationId,
    incrementQuery: true,
  });

  console.log(JSON.stringify(result));
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
