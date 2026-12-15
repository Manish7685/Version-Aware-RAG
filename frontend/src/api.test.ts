import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";

function respond(body: unknown, status = 200) {
  // A fresh Response per call: a body can be read only once.
  const fetchMock = vi.fn().mockImplementation(async () =>
    new Response(typeof body === "string" ? body : JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("builds a filtered search URL and omits an absent version", async () => {
    const f = respond({ hits: [], latency_ms: 1, first_stage: null });
    await api.search("date_trunc", "1.5", "hybrid", 10, true);
    const url = new URL(f.mock.calls[0][0], "http://x");
    expect(url.pathname.endsWith("/search")).toBe(true);
    expect(Object.fromEntries(url.searchParams)).toEqual({ q: "date_trunc", method: "hybrid", k: "10", version: "1.5" });

    await api.search("q", null, "bm25", 5, true);
    expect(new URL(f.mock.calls[1][0], "http://x").searchParams.has("version")).toBe(false);
  });

  it("sends filter=false only when the version filter is off", async () => {
    const f = respond({ hits: [], latency_ms: 1, first_stage: null });
    await api.search("q", "2.0", "dense", 10, false);
    expect(new URL(f.mock.calls[0][0], "http://x").searchParams.get("filter")).toBe("false");
  });

  it("posts the answer request as JSON", async () => {
    const f = respond({ abstain: true });
    await api.answer("What changed?", "1.4", "rerank");
    const [, init] = f.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ question: "What changed?", version: "1.4", method: "rerank" });
  });

  it("joins the versions of a comparison", async () => {
    const f = respond({ results: {} });
    await api.compare("q", ["1.4", "2.0"], "hybrid");
    expect(new URL(f.mock.calls[0][0], "http://x").searchParams.get("versions")).toBe("1.4,2.0");
  });

  it("reports a string error detail", async () => {
    respond({ detail: "no Gemini key configured" }, 503);
    await expect(api.answer("q", null, "hybrid")).rejects.toThrow("no Gemini key configured");
  });

  it("joins FastAPI validation messages", async () => {
    respond({ detail: [{ msg: "too short" }, { msg: "unknown version" }, {}] }, 422);
    await expect(api.search("q", "9.9", "bm25")).rejects.toThrow("too short; unknown version; invalid input");
  });

  it("falls back to the status when the body is not JSON", async () => {
    respond("<html>oops</html>", 500);
    await expect(api.health()).rejects.toThrow("Request failed (500)");
  });
});
