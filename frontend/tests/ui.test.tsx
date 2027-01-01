import test from "node:test";
import assert from "node:assert/strict";
import { renderToStaticMarkup as render } from "react-dom/server";
import { Cards } from "../components/Queue";
import { Badge, ErrorBox } from "../components/common";
import {
  pollDelay,
  api,
  amount,
  itemSum,
  validateFile,
  RequestError,
} from "../lib/api";

test("status and summary navigation use the real status keys", () => {
  assert.match(render(<Badge status="under_review" />), /Under Review/);
  const html = render(
    <Cards counts={{ draft: 2, under_review: 0, approved: 11, rejected: 0 }} />
  );
  assert.match(html, /href="#invoices\/approved"/);
  assert.match(html, />11</);
  assert.doesNotMatch(
    render(
      <Cards counts={{ draft: 0, under_review: 0, approved: 0, rejected: 0 }} />
    ),
    /NaN/
  );
});
test("errors use live alerts and escape server messages", () => {
  assert.match(
    render(<ErrorBox error="<test>" />),
    /role="alert".*&lt;test&gt;/
  );
  assert.equal(render(<ErrorBox error="" />), "");
});
test("currency values stay in cents", () => {
  assert.equal(
    itemSum(
      ["0.10", "0.20"].map((amount) => ({ description: "Test", amount }))
    ),
    "0.30"
  );
  assert.equal(itemSum([{ description: "Test", amount: "0.005" }]), null);
  assert.equal(amount("1234.56", "EUR"), "1,234.56 EUR");
});
test("invalid PDF extension, size and type", () => {
  for (const f of [
    new File(["a"], "a.txt"),
    new File([], "b.pdf", { type: "application/pdf" }),
    new File(["x"], "a.pdf", { type: "text/plain" }),
    new File([new Uint8Array(5242881)], "a.pdf", { type: "application/pdf" }),
  ])
    assert.ok(validateFile(f));
});
test("API uses session CSRF and reports conflicts", async (t) => {
  Object.defineProperty(globalThis, "document", {
    configurable: true,
    value: { cookie: "csrftoken=synthetic" },
  });
  t.after(() => Reflect.deleteProperty(globalThis, "document"));
  t.mock.method(
    globalThis,
    "fetch",
    async (path: string, options: RequestInit) => {
      assert.equal(path, "/api/invoices/2/approve/");
      assert.equal(options.credentials, "same-origin");
      assert.equal(
        new Headers(options.headers).get("X-CSRFToken"),
        "synthetic"
      );
      return Response.json({ detail: "Already approved" }, { status: 409 });
    }
  );
  await assert.rejects(
    api.write(2, "approve"),
    (e) =>
      e instanceof RequestError &&
      e.status === 409 &&
      e.message === "Already approved"
  );
});

import { Totals } from "../components/Finance";
test("simulated totals preserve cents, zero and currency", () => {
  const html = render(
    <Totals
      unit="EUR"
      balances={{
        total: "1234.56",
        paid: "1234.56",
        outstanding: "0.00",
        claimed: "1000.00",
        expected: "800.00",
        received: "800.00",
        due: "0.00",
        out_of_pocket: "434.56",
      }}
    />
  );
  assert.match(html, /Outstanding<\/dt><dd>0.00 EUR/);
  assert.match(html, /Out of pocket<\/dt><dd>434.56 EUR/);
  assert.doesNotMatch(html, /USD/);
});

test("job polling backs off to an eight-second cap", () => {
  assert.deepEqual(
    [0, 1, 2, 3, 40].map(pollDelay),
    [1000, 2000, 4000, 8000, 8000]
  );
});
