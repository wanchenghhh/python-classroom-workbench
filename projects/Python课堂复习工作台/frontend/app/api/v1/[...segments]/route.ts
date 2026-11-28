const WEB_HOST = "127.0.0.1:3000";
const BACKEND = "http://127.0.0.1:8000/api/v1";

function errorResponse(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status, headers: { "Cache-Control": "no-store" } });
}

async function forward(
  request: Request,
  { params }: { params: Promise<{ segments: string[] }> },
) {
  if (request.headers.get("host") !== WEB_HOST) {
    return errorResponse(403, "origin_denied", "请从本机工作台地址访问。");
  }
  const { segments } = await params;
  if (segments.some((segment) => !/^[a-z0-9-]+$/.test(segment))) {
    return errorResponse(404, "not_found", "没有找到这条记录。");
  }
  const url = new URL(request.url);
  const headers = new Headers();
  for (const name of ["origin", "content-type", "sec-fetch-site"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const body = request.method === "GET" ? undefined : await request.text();
  if (body && body.length > 16000) {
    return errorResponse(413, "invalid_request", "提交内容过长。");
  }
  try {
    const result = await fetch(`${BACKEND}/${segments.join("/")}${url.search}`, {
      method: request.method, headers, body, cache: "no-store", redirect: "error",
      signal: AbortSignal.timeout(15000),
    });
    return new Response(result.body, {
      status: result.status,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });
  } catch {
    return errorResponse(503, "backend_unavailable", "无法连接工作台后端。请确认本机服务已启动。");
  }
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
