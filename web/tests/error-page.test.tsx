import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import ErrorPage from "@/app/error";

describe("error page", () => {
  it("never shows the error message or stack, only the digest", () => {
    const err = Object.assign(new Error("relation \"videos\" does not exist SELECT * FROM secret"), {
      digest: "12345",
    });
    const html = renderToStaticMarkup(<ErrorPage error={err} reset={() => {}} />);
    expect(html).toContain("Something went wrong");
    expect(html).toContain("12345");
    expect(html).not.toContain("SELECT");
    expect(html).not.toContain("does not exist");
    expect(html).not.toMatch(/\s+at \S+ \(/);
  });
});
