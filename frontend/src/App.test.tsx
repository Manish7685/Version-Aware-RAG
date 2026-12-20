import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { AnswerResponse, Hit } from "./api";

const hit = (over: Partial<Hit> = {}): Hit => ({
  chunk_id: "c-1",
  version: "1.5",
  source_path: "docs/1.5/sql/functions/date.md",
  section: "date_trunc",
  snippet: "date_trunc returns a DATE.",
  score: 0.5,
  compatible: true,
  ...over,
});

const answer = (over: Partial<AnswerResponse> = {}): AnswerResponse => ({
  question: "q",
  version: "1.5",
  abstain: false,
  short_answer: "DATE",
  explanation: "The 1.5 documentation says so.",
  citations: [hit({ chunk_id: "c-cite" })],
  retrieved: [hit({ chunk_id: "c-1" }), hit({ chunk_id: "c-2" })],
  flags: [],
  latency_ms: 12.4,
  ...over,
});

type Routes = Record<string, () => Response | Promise<Response>>;

function backend(routes: Routes = {}, methods = ["hybrid", "bm25", "rerank"]) {
  const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status });
  const all: Routes = {
    "/versions": () => json({ versions: ["1.2", "1.4", "1.5", "2.0"].map((v) => ({ version: v, package: v })) }),
    "/health": () => json({ status: "ok", chunks: 31438, methods }),
    ...routes,
  };
  const fetchMock = vi.fn(async (input: string) => {
    const path = new URL(input, "http://x").pathname.replace(/^\/api/, "");
    const route = all[path];
    return route ? route() : json({ detail: "not found" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, json };
}

// "Search" names both the navigation tab and, once that tab is open, the action button.
const openSearchTab = () => fireEvent.click(screen.getByRole("button", { name: "Search" }));
const searchButton = () => screen.getAllByRole("button", { name: "Search" })[1];

beforeEach(() => window.history.replaceState({}, "", "/"));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("shows the indexed count and offers only the methods the backend built", async () => {
    backend();
    render(<App />);
    await screen.findByText("31,438 documentation passages indexed");
    const options = screen.getAllByRole("option").map((o) => o.textContent);
    expect(options.some((t) => t?.includes("cross-encoder"))).toBe(true);
    expect(options.some((t) => t?.includes("late interaction"))).toBe(false); // not built
  });

  it("says when the backend is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    render(<App />);
    await screen.findByText("Backend unavailable");
  });

  it("disables Answer for a query shorter than three characters", async () => {
    backend();
    render(<App />);
    await screen.findByText(/passages indexed/);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "ab" } });
    expect((screen.getByRole("button", { name: "Answer" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("renders a cited answer with its evidence", async () => {
    const { json } = backend({ "/answer": () => json(answer()) });
    render(<App />);
    await screen.findByText(/passages indexed/);
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    await screen.findByText("DATE");
    expect(screen.getByText("Cited evidence")).toBeTruthy();
    expect(screen.getByText("Retrieved passages (2)")).toBeTruthy();
    expect(screen.queryByText("Abstained")).toBeNull();
  });

  it("renders an abstention instead of an answer", async () => {
    const { json } = backend({ "/answer": () => json(answer({ abstain: true, short_answer: "", citations: [], flags: ["no_evidence"] })) });
    render(<App />);
    await screen.findByText(/passages indexed/);
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    await screen.findByText("Abstained");
    expect(screen.getByText("The documentation for this version does not support an answer.")).toBeTruthy();
    expect(screen.getByText("Flags: no_evidence")).toBeTruthy();
  });

  it("shows the server's error message when the answer fails", async () => {
    const { json } = backend({ "/answer": () => json({ detail: "no Gemini key configured" }, 503) });
    render(<App />);
    await screen.findByText(/passages indexed/);
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("no Gemini key configured");
  });

  it("marks wrong-version passages when the version filter is off", async () => {
    const { json, fetchMock } = backend({
      "/search": () =>
        json({
          hits: [hit({ chunk_id: "c-ok" }), hit({ chunk_id: "c-bad", version: "1.2", compatible: false })],
          latency_ms: 3,
          first_stage: null,
        }),
    });
    render(<App />);
    await screen.findByText(/passages indexed/);
    openSearchTab();
    fireEvent.click(searchButton());
    await screen.findByText("DuckDB 1.2");
    fireEvent.click(screen.getByRole("checkbox", { name: /Version filter/ }));
    fireEvent.click(searchButton());
    await waitFor(() => {
      const last = fetchMock.mock.calls.at(-1)![0];
      expect(new URL(last, "http://x").searchParams.get("filter")).toBe("false");
    });
    expect(screen.getByText("DuckDB 1.2").className).toContain("rose"); // incompatible: red
    expect(screen.getAllByText("DuckDB 1.5")[0].className).not.toContain("rose");
  });

  it("shows how far a reranked passage moved from its first-stage rank", async () => {
    const { json } = backend({
      "/search": () => json({ hits: [hit({ chunk_id: "c-a", base_rank: 3 })], latency_ms: 5, first_stage: "hybrid" }),
    });
    render(<App />);
    await screen.findByText(/passages indexed/);
    openSearchTab();
    fireEvent.click(searchButton());
    await screen.findByText("hybrid #3 → #1 (up 2)");
  });

  it("disables Compare when no version is ticked", async () => {
    backend();
    render(<App />);
    await screen.findByText(/passages indexed/);
    fireEvent.click(screen.getByRole("button", { name: "Compare versions" }));
    for (const v of ["1.4", "1.5", "2.0"]) fireEvent.click(screen.getByRole("checkbox", { name: v }));
    expect((screen.getByRole("button", { name: "Compare" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
