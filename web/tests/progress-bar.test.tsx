import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ProgressFill } from "@/components/progress-bar";

// T163: the bar shows the finished steps in server-rendered HTML.
describe("ProgressFill", () => {
  it("sets the width as an attribute, not a style", () => {
    const html = renderToStaticMarkup(<ProgressFill done={3} total={15} />);
    expect(html).toContain('width="20%"');
    expect(html).not.toContain("style=");
  });
});
