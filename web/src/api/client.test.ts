import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, createThread, listTools, streamChat } from "./client";

describe("API client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("attaches X-API-Key header when provided", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ thread_id: "thread-abc" }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const res = await createThread("secret-key-123");
    expect(res.thread_id).toBe("thread-abc");

    const [, init] = fetchMock.mock.calls[0]!;
    const headers = init?.headers as Headers;
    expect(headers.get("X-API-Key")).toBe("secret-key-123");
  });

  it("maps ErrorResponse JSON payloads to ApiError with requestId", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error_code: "thread_conflict",
          message: "Another request is already running.",
          request_id: "req-99",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(
      streamChat({
        message: "hi",
        threadId: "t-1",
        onEvent: () => undefined,
      }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 409,
      errorCode: "thread_conflict",
      requestId: "req-99",
    });
  });

  it("surfaces 401 unauthorized cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error_code: "unauthorized",
          message: "Invalid or missing API key.",
          request_id: "req-auth",
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );

    try {
      await listTools(null);
      throw new Error("Expected ApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect((err as ApiError).status).toBe(401);
      expect((err as ApiError).errorCode).toBe("unauthorized");
    }
  });
});
