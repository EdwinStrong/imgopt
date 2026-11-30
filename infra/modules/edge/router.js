function handler(event) {
  var request = event.request;
  var uri = request.uri;

  if (uri === "/") {
    var header = request.headers["accept-language"];
    var languages = header ? header.value.toLowerCase() : "";
    var target = languages.indexOf("en") === 0 ? "/en/" : "/es/";
    return {
      statusCode: 302,
      statusDescription: "Found",
      headers: { location: { value: target } }
    };
  }

  if (uri.endsWith("/")) {
    request.uri = uri + "index.html";
  } else if (uri.indexOf(".") === -1) {
    request.uri = uri + "/index.html";
  }

  return request;
}
