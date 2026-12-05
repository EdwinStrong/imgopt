#!/usr/bin/env node
// Generates the AWS architecture drawing for imgopt (draw.io XML).
// Render it to PNG with `node scripts/diagrams/render-png.mjs`.
//
// Style follows the owner's portfolio standard: official mxgraph.aws4 icons,
// one real AWS Cloud boundary, orthogonal open arrows, no tier boxes, no
// numbered callouts, no legend. Only services that exist in the plan are drawn;
// WAF, API Gateway and CloudWatch are intentionally left out.
//
// Helpers adapted from the portfolio's scripts/diagrams/build-drawio.mjs.

import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const outDir = resolve(__dirname, "..", "..", "docs", "architecture");

const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

const FONT = "fontFamily=Helvetica;";
const INK = "#232F3E";
const LINE = "#545B64";
const GREY = "#7D8998";
const ROLE = "#5A6C86";
const ICON = 78;
const HALF = ICON / 2;
const NAME_PX = 14;
const ROLE_PX = 12;
const EDGE_PX = 13;
const GROUP_PX = 14;

const C = {
  compute: "#ED7100",
  database: "#C925D1",
  network: "#8C4FFF",
  storage: "#7AA116",
  security: "#DD344C",
  frontend: "#DD344C",
  management: "#E7157B",
  general: "#232F3D",
};

const POINTS =
  "points=[[0,0,0],[0.25,0,0],[0.5,0,0],[0.75,0,0],[1,0,0],[0,1,0],[0.25,1,0],[0.5,1,0],[0.75,1,0],[1,1,0],[0,0.25,0],[0,0.5,0],[0,0.75,0],[1,0.25,0],[1,0.5,0],[1,0.75,0]]";

const label = (name, role) =>
  `${esc(name)}${
    role
      ? `<div><i style="font-size:${ROLE_PX}px;color:${ROLE}">${esc(role)}</i></div>`
      : ""
  }`;

function iconCell(s) {
  const pos = s.labelTop
    ? "verticalLabelPosition=top;verticalAlign=bottom;"
    : "verticalLabelPosition=bottom;verticalAlign=top;";
  const common = `sketch=0;outlineConnect=0;fontColor=${INK};dashed=0;${pos}align=center;html=1;fontSize=${NAME_PX};fontStyle=0;aspect=fixed;${FONT}`;
  const style =
    s.kind === "general"
      ? `${common}gradientColor=none;fillColor=${C.general};strokeColor=none;pointerEvents=1;shape=mxgraph.aws4.${s.shape};`
      : `${common}${POINTS};fillColor=${s.color};strokeColor=#ffffff;shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.${s.shape};`;
  return `<mxCell id="${s.id}" style="${style}" value="${esc(
    label(s.name, s.role)
  )}" vertex="1" parent="1"><mxGeometry x="${s.x - HALF}" y="${
    s.y - HALF
  }" width="${ICON}" height="${ICON}" as="geometry" /></mxCell>`;
}

const GROUP_POINTS =
  "points=[[0,0],[0.25,0],[0.5,0],[0.75,0],[1,0],[1,0.25],[1,0.5],[1,0.75],[1,1],[0.75,1],[0.5,1],[0.25,1],[0,1],[0,0.75],[0,0.5],[0,0.25]]";

function groupCell(g) {
  const base = `outlineConnect=0;gradientColor=none;html=1;whiteSpace=wrap;fontSize=${GROUP_PX};fontStyle=0;fillColor=none;verticalAlign=top;align=left;container=1;pointerEvents=0;collapsible=0;recursiveResize=0;${FONT}`;
  let style;
  if (g.type === "aws") {
    style = `${GROUP_POINTS};${base}shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_aws_cloud;strokeColor=${INK};fontColor=${INK};spacingLeft=30;spacingTop=8;dashed=0;`;
  } else {
    style = `${base}rounded=0;strokeColor=${GREY};fontColor=${GREY};spacingLeft=10;spacingTop=2;dashed=1;`;
  }
  return `<mxCell id="${g.id}" style="${style}" value="${esc(
    g.title
  )}" vertex="1" parent="1"><mxGeometry x="${g.x}" y="${g.y}" width="${
    g.w
  }" height="${g.h}" as="geometry" /></mxCell>`;
}

function edgeCell(e) {
  const wp = e.points
    ? `<Array as="points">${e.points
        .map(([x, y]) => `<mxPoint x="${x}" y="${y}" />`)
        .join("")}</Array>`
    : "";
  const pos = [
    e.exit ? `exitX=${e.exit[0]};exitY=${e.exit[1]};exitDx=0;exitDy=0;` : "",
    e.entry
      ? `entryX=${e.entry[0]};entryY=${e.entry[1]};entryDx=0;entryDy=0;`
      : "",
  ].join("");
  const arrows = `endArrow=open;endFill=0;endSize=8;${
    e.both ? "startArrow=open;startFill=0;startSize=8;" : ""
  }`;
  const style = `edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jumpStyle=arc;jumpSize=6;jettySize=auto;html=1;strokeWidth=1.5;strokeColor=${LINE};${arrows}${pos}${FONT}`;
  return `<mxCell id="${e.id}" style="${style}" edge="1" parent="1" source="${e.from}" target="${e.to}"><mxGeometry relative="1" as="geometry">${wp}</mxGeometry></mxCell>`;
}

// Edge text sits next to a line, never on it. (x, y) is the centre.
function textCell(id, t) {
  const w = t.w ?? Math.max(44, t.text.length * 7.4 + 10);
  return `<mxCell id="${id}" style="text;html=1;align=center;verticalAlign=middle;whiteSpace=nowrap;fontSize=${EDGE_PX};fontColor=${INK};strokeColor=none;fillColor=none;labelBackgroundColor=none;${FONT}" value="${esc(
    t.text
  )}" vertex="1" parent="1"><mxGeometry x="${t.x - w / 2}" y="${
    t.y - 10
  }" width="${w}" height="20" as="geometry" /></mxCell>`;
}

function build(spec) {
  const out = [];
  out.push(
    `<mxCell id="sheet" style="rounded=0;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=none;container=0;pointerEvents=0;" value="" vertex="1" parent="1"><mxGeometry x="0" y="0" width="${spec.w}" height="${spec.h}" as="geometry" /></mxCell>`
  );
  spec.groups.forEach((g) => out.push(groupCell(g)));
  spec.icons.forEach((s) => out.push(iconCell(s)));
  spec.edges.forEach((e) => out.push(edgeCell(e)));
  spec.labels.forEach((t, i) => out.push(textCell(`edge-label-${i}`, t)));
  return `<mxfile host="Electron" version="29.6.1">
  <diagram name="${esc(spec.name)}" id="diagram-1">
    <mxGraphModel dx="1400" dy="900" grid="0" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="0" pageScale="1" pageWidth="${
      spec.w
    }" pageHeight="${spec.h}" math="0" shadow="0">
      <root>
        <mxCell id="0" />
        <mxCell id="1" parent="0" />
        ${out.join("\n        ")}
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
`;
}

// Anchors ------------------------------------------------------------------
const R = [1, 0.5];
const L = [0, 0.5];
const T = [0.5, 0];
const B = [0.5, 1];

const spec = {
  name: "imgopt-aws",
  w: 1350,
  h: 1100,
  groups: [
    {
      id: "g-aws",
      type: "aws",
      title: "AWS Cloud",
      x: 360,
      y: 100,
      w: 900,
      h: 900,
    },
  ],
  icons: [
    {
      id: "users",
      kind: "general",
      shape: "users",
      name: "Browser",
      role: "upload, poll, download",
      x: 90,
      y: 400,
      labelTop: true,
    },
    {
      id: "cloudflare",
      kind: "general",
      shape: "internet",
      name: "Cloudflare",
      role: "proxy, rate limit, Turnstile",
      x: 270,
      y: 400,
      labelTop: true,
    },
    {
      id: "cf",
      color: C.network,
      shape: "cloudfront",
      name: "Amazon CloudFront",
      role: "OAC, signed URLs",
      x: 460,
      y: 400,
    },
    {
      id: "site",
      color: C.storage,
      shape: "s3",
      name: "Amazon S3",
      role: "Astro static site",
      x: 660,
      y: 180,
    },
    {
      id: "ssm",
      color: C.management,
      shape: "systems_manager",
      name: "AWS Systems Manager",
      role: "Parameter Store",
      x: 880,
      y: 180,
      labelTop: true,
    },
    {
      id: "api",
      color: C.compute,
      shape: "lambda",
      name: "AWS Lambda",
      role: "FastAPI + Web Adapter",
      x: 660,
      y: 400,
    },
    {
      id: "dynamo",
      color: C.database,
      shape: "dynamodb",
      name: "Amazon DynamoDB",
      role: "image + OCR job state",
      x: 880,
      y: 400,
      labelTop: true,
    },
    {
      id: "outputs",
      color: C.storage,
      shape: "s3",
      name: "Amazon S3",
      role: "variants + OCR text",
      x: 660,
      y: 620,
      labelTop: true,
    },
    {
      id: "worker",
      color: C.compute,
      shape: "lambda",
      name: "AWS Lambda",
      role: "Rust image pipeline",
      x: 880,
      y: 620,
      labelTop: true,
    },
    {
      id: "ocr-worker",
      color: C.compute,
      shape: "lambda",
      name: "AWS Lambda",
      role: "Rust OCR pipeline",
      x: 1100,
      y: 620,
      labelTop: true,
    },
    {
      id: "uploads",
      color: C.storage,
      shape: "s3",
      name: "Amazon S3",
      role: "image + OCR uploads",
      x: 660,
      y: 840,
    },
    {
      id: "sqs",
      color: C.management,
      shape: "sqs",
      name: "Amazon SQS",
      role: "image jobs + DLQ",
      x: 880,
      y: 840,
    },
    {
      id: "ocr-sqs",
      color: C.management,
      shape: "sqs",
      name: "Amazon SQS",
      role: "OCR jobs + DLQ",
      x: 1100,
      y: 840,
    },
  ],
  edges: [
    { id: "e-users-cf", from: "users", to: "cloudflare", exit: R, entry: L },
    { id: "e-cf-cloudfront", from: "cloudflare", to: "cf", exit: R, entry: L },
    {
      id: "e-cloudfront-site",
      from: "cf",
      to: "site",
      exit: T,
      entry: L,
      points: [[460, 180]],
    },
    { id: "e-cloudfront-api", from: "cf", to: "api", exit: R, entry: L },
    {
      id: "e-cloudfront-outputs",
      from: "cf",
      to: "outputs",
      exit: [1, 0.25],
      entry: L,
      points: [[540, 420], [540, 620]],
    },
    {
      id: "e-users-uploads",
      from: "users",
      to: "uploads",
      exit: B,
      entry: L,
      points: [[90, 840]],
    },
    { id: "e-api-dynamo", from: "api", to: "dynamo", exit: R, entry: L },
    {
      id: "e-api-ssm",
      from: "api",
      to: "ssm",
      exit: [0.25, 0],
      entry: B,
      points: [[640, 300], [880, 300]],
    },
    {
      id: "e-api-outputs",
      from: "api",
      to: "outputs",
      exit: [0.2, 1],
      entry: [0.25, 1],
      points: [[636, 500], [560, 500], [560, 700], [640, 700]],
    },
    { id: "e-uploads-sqs", from: "uploads", to: "sqs", exit: R, entry: L },
    { id: "e-sqs-worker", from: "sqs", to: "worker", exit: T, entry: B },
    { id: "e-worker-outputs", from: "worker", to: "outputs", exit: L, entry: R },
    { id: "e-worker-dynamo", from: "worker", to: "dynamo", exit: T, entry: B },
    {
      id: "e-worker-uploads",
      from: "worker",
      to: "uploads",
      exit: [0, 0.9],
      entry: T,
      points: [[820, 651], [820, 780], [660, 780]],
    },
    {
      id: "e-uploads-ocr-sqs",
      from: "uploads",
      to: "ocr-sqs",
      exit: B,
      entry: B,
      points: [[660, 960], [1100, 960]],
    },
    { id: "e-ocr-sqs-worker", from: "ocr-sqs", to: "ocr-worker", exit: T, entry: B },
    {
      id: "e-ocr-worker-outputs",
      from: "ocr-worker",
      to: "outputs",
      exit: L,
      entry: B,
      points: [[1000, 620], [1000, 740], [660, 740]],
    },
    {
      id: "e-ocr-worker-dynamo",
      from: "ocr-worker",
      to: "dynamo",
      exit: R,
      entry: R,
      points: [[1180, 620], [1180, 400]],
    },
  ],
  labels: [
    { text: "/*", x: 500, y: 270, w: 24 },
    { text: "origin auth", x: 365, y: 382, w: 92 },
    { text: "/api/*", x: 560, y: 380, w: 56 },
    { text: "/files/*", x: 502, y: 530, w: 60 },
    { text: "ocr text", x: 600, y: 680, w: 70 },
    { text: "presigned POST", x: 250, y: 820, w: 118 },
    { text: "ObjectCreated", x: 770, y: 820, w: 104 },
    { text: "GetObject", x: 760, y: 760, w: 78 },
    { text: "secrets", x: 760, y: 285, w: 54 },
    { text: "jobs", x: 770, y: 380, w: 38 },
    { text: "variants", x: 770, y: 600, w: 58 },
    { text: "ocr/uploads/*", x: 880, y: 948, w: 100 },
    { text: "text artifacts", x: 880, y: 722, w: 92 },
    { text: "ocr jobs", x: 1220, y: 510, w: 58 },
  ],
};

mkdirSync(outDir, { recursive: true });
writeFileSync(resolve(outDir, `${spec.name}.drawio`), build(spec), "utf8");
console.log(`docs/architecture/${spec.name}.drawio`);
