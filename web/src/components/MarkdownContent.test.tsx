import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MarkdownContent } from "./MarkdownContent";

describe("MarkdownContent XSS safety", () => {
  it("neutralizes raw script tags, inline event handlers, and javascript URLs", () => {
    const malicious = [
      "Hello **world**",
      "<script>window.__xss = true;</script>",
      '<img src="x" onerror="window.__xss = true" />',
      "[Click me](javascript:alert(1))",
      "[Safe link](https://example.com)",
    ].join("\n\n");

    const { container } = render(<MarkdownContent content={malicious} />);

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect((window as unknown as Record<string, unknown>).__xss).toBeUndefined();

    // Unsafe javascript: link is rendered without an executable href.
    const unsafeLink = screen.getByText("Click me").closest("a");
    expect(unsafeLink).toBeNull();

    // Safe https link keeps safe target/rel attributes.
    const safeLink = screen.getByRole("link", { name: "Safe link" });
    expect(safeLink).toHaveAttribute("href", "https://example.com");
    expect(safeLink).toHaveAttribute("rel", "noopener noreferrer");
    expect(safeLink).toHaveAttribute("target", "_blank");
  });

  it("renders fenced code blocks with copy button", () => {
    const md = "```python\nprint('hello')\n```";
    render(<MarkdownContent content={md} />);
    expect(screen.getByText("python")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /copy/i })).toBeInTheDocument();
  });
});
