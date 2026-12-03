function handler(event) {
  var request = event.request;
  var expected = "__ORIGIN_SECRET__";
  var provided = request.headers["x-imgopt-origin-auth"];

  if (!provided || provided.value !== expected) {
    return {
      statusCode: 403,
      statusDescription: "Forbidden",
      headers: {
        "content-type": { value: "application/problem+json" },
        "cache-control": { value: "no-store" }
      },
      body: JSON.stringify({
        type: "about:blank",
        title: "Forbidden",
        status: 403,
        detail: "The request did not come through the expected edge."
      })
    };
  }

  return request;
}
