import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiKeyModal } from "./ApiKeyModal";
import { Composer } from "./Composer";
import { ToolTraceList } from "./ToolTraceList";

describe("Composer", () => {
  it("submits on Enter, keeps newline on Shift+Enter, and swaps to Stop while streaming", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const onStop = vi.fn();
    const onChange = vi.fn();

    const { rerender } = render(
      <Composer
        value="Hello"
        streaming={false}
        onChange={onChange}
        onSend={onSend}
        onStop={onStop}
      />,
    );

    const textarea = screen.getByLabelText("Message input");
    await user.type(textarea, "{Enter}");
    expect(onSend).toHaveBeenCalledTimes(1);

    await user.type(textarea, "{Shift>}{Enter}{/Shift}");
    expect(onSend).toHaveBeenCalledTimes(1);

    rerender(
      <Composer
        value="Hello"
        streaming={true}
        onChange={onChange}
        onSend={onSend}
        onStop={onStop}
      />,
    );
    await user.click(screen.getByRole("button", { name: /stop/i }));
    expect(onStop).toHaveBeenCalledTimes(1);
  });
});

describe("ToolTraceList", () => {
  it("toggles metadata-only tool details on click", async () => {
    const user = userEvent.setup();
    render(
      <ToolTraceList
        toolCalls={[
          {
            id: "call-abcdef123456",
            name: "multiply",
            status: "completed",
            durationMs: 12.34,
            truncated: false,
          },
        ]}
      />,
    );

    const toggle = screen.getByRole("button", { name: /multiply/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("12.34 ms")).toBeInTheDocument();
    expect(screen.getByText(/Metadata only/i)).toBeInTheDocument();
  });
});

describe("ApiKeyModal", () => {
  it("saves entered API key via callback and clears when requested", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn();
    const onClear = vi.fn();
    const onClose = vi.fn();

    render(
      <ApiKeyModal
        open={true}
        initialKey="existing-key"
        onSave={onSave}
        onClear={onClear}
        onClose={onClose}
      />,
    );

    const input = screen.getByLabelText("API Key");
    expect(input).toHaveAttribute("type", "password");
    await user.clear(input);
    await user.type(input, "new-key-456");
    await user.click(screen.getByRole("button", { name: "Save Key" }));
    expect(onSave).toHaveBeenCalledWith("new-key-456");

    await user.click(screen.getByRole("button", { name: "Clear Key" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });
});
