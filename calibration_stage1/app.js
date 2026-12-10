function inFrame([x, y], [width, height]) {
  return x >= 0 && x < width && y >= 0 && y < height;
}

export function isCameraId(value) {
  return typeof value === "string" && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value)
    && !/^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i.test(value);
}

export function originalPixel(clientX, clientY, rect, [width, height]) {
  if (rect.width <= 0 || rect.height <= 0) return null;
  const point = [
    (clientX - rect.left) * width / rect.width,
    (clientY - rect.top) * height / rect.height,
  ];
  return inFrame(point, [width, height]) ? point.map(Math.floor) : null;
}

export function laneIssue(polygon) {
  if (polygon.length < 3 || polygon.length > 64) return "需要 3 至 64 个顶点。";
  if (new Set(polygon.map(point => point.join(","))).size !== polygon.length) return "顶点不能重复。";
  const edges = polygon.map((a, i) => [a, polygon[(i + 1) % polygon.length]]);
  if (!edges.reduce((area, [a, b]) => area + (a[0] * b[1] - a[1] * b[0]), 0)) {
    return "轮廓需要围出有效面积。";
  }
  const cross = (a, b, p) => (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
  const onEdge = (a, b, p) => Math.abs(cross(a, b, p)) < 1e-9 && p.every(
    (value, i) => value >= Math.min(a[i], b[i]) - 1e-9 && value <= Math.max(a[i], b[i]) + 1e-9,
  );
  for (const [i, [a, b]] of edges.entries()) {
    for (let j = i + 2; j < edges.length; j += 1) {
      if (i === 0 && j === edges.length - 1) continue;
      const [c, d] = edges[j];
      if ((cross(a, b, c) * cross(a, b, d) < 0 && cross(c, d, a) * cross(c, d, b) < 0)
          || onEdge(a, b, c) || onEdge(a, b, d) || onEdge(c, d, a) || onEdge(c, d, b)) {
        return "轮廓边界不能自交，请撤销顶点后调整。";
      }
    }
  }
  return "";
}

function startEditor() {
  const byId = id => document.getElementById(id);
  const on = (id, event, handler) => byId(id).addEventListener(event, handler);
  const viewport = byId("viewport");
  const frame = byId("frame");
  const marks = byId("marks");
  const dialog = byId("point-dialog");
  const zoomButtons = [...document.querySelectorAll("[data-zoom]")];
  const state = {
    session: null, annotations: { lanes: [], points: [] }, saved: "",
    draft: null, lane: null, point: null, editing: null, pointHistory: [],
    mode: "browse", zoom: "fit", scale: 1, busy: false, conflict: false,
  };

  const dirty = () => state.session && JSON.stringify(state.annotations) !== state.saved;
  const note = (text, error = false) => {
    const message = byId("message");
    message.textContent = text;
    message.hidden = !text;
    message.dataset.error = String(error);
  };
  const timeLabel = value => new Date(value).toLocaleString("zh-CN", {
    timeZone: "Asia/Hong_Kong", hourCycle: "h23",
  });
  const available = () => Boolean(state.session && !state.busy);
  const drawing = () => available() && state.mode !== "browse";

  function svg(tag, attributes, text) {
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    if (text) element.textContent = text;
    return element;
  }

  function draw() {
    if (!state.session) return;
    const inverse = 1 / state.scale;
    const shapes = state.annotations.lanes.map(lane => svg("polygon", {
      points: lane.polygon.map(point => point.join(",")).join(" "),
      class: lane.id === state.lane ? "lane-shape selected" : "lane-shape",
    }));
    if (state.draft) {
      const vertices = state.draft.polygon;
      shapes.push(svg("polyline", { points: vertices.map(point => point.join(",")).join(" "), class: "draft-shape" }));
      for (const [cx, cy] of vertices) shapes.push(svg("circle", { cx, cy, r: 3.5 * inverse, class: "vertex-mark" }));
    }
    const [width] = state.session.frame_size;
    for (const point of state.annotations.points) {
      const left = point.x > width - 48 * inverse;
      shapes.push(svg("circle", {
        cx: point.x, cy: point.y, r: 4.5 * inverse,
        class: point.id === state.point ? "point-mark selected" : "point-mark",
      }));
      shapes.push(svg("text", {
        x: point.x + (left ? -8 : 8) * inverse,
        y: point.y + (point.y < 16 * inverse ? 16 : -8) * inverse,
        "text-anchor": left ? "end" : "start", "font-size": 13 * inverse,
        "stroke-width": 3 * inverse, class: "mark-label",
      }, point.id));
    }
    marks.replaceChildren(...shapes);
  }

  function resize() {
    if (!state.session) return;
    const [width, height] = state.session.frame_size;
    state.scale = state.zoom === "fit"
      ? Math.min(viewport.clientWidth / width, viewport.clientHeight / height, 1)
      : Number(state.zoom);
    if (state.scale <= 0) return;
    frame.style.width = `${width * state.scale}px`;
    frame.style.height = `${height * state.scale}px`;
    draw();
  }

  function displayControls() {
    const ready = available();
    const draft = state.draft;
    const edited = dirty();
    const status = byId("save-state");
    status.dataset.dirty = String(Boolean(edited || draft));
    const label = state.busy ? "正在保存…"
      : state.conflict ? "版本冲突"
      : draft || edited ? "有未保存的标注"
      : state.session?.saved_at ? `已保存 · 版本 ${state.session.revision}`
      : state.session ? "尚未保存" : "正在加载";
    if (status.textContent !== label) status.textContent = label;
    byId("reload").disabled = state.busy;
    byId("save").disabled = !ready || Boolean(draft) || state.conflict || !edited;
    byId("export").disabled = !ready || Boolean(draft);
    byId("new-lane").disabled = !ready || Boolean(draft);
    byId("lane-draft").hidden = !draft;
    byId("finish-lane").disabled = !ready || !draft || draft.polygon.length < 3;
    byId("undo-vertex").disabled = !ready || !draft?.polygon.length;
    byId("cancel-lane").disabled = !ready;
    byId("delete-lane").hidden = !state.lane || Boolean(draft);
    byId("delete-lane").disabled = !ready;
    byId("undo-point").disabled = !ready || state.pointHistory.length === 0;
    byId("browse").disabled = byId("point-mode").disabled = !ready || Boolean(draft);
    byId("browse").setAttribute("aria-pressed", state.mode === "browse");
    byId("point-mode").setAttribute("aria-pressed", state.mode === "point");
    for (const button of zoomButtons) {
      button.disabled = !ready;
      button.setAttribute("aria-pressed", button.dataset.zoom === state.zoom);
    }
    frame.dataset.drawing = String(drawing());
    for (const id of ["input-x", "input-y", "add-coordinate"]) byId(id).disabled = !drawing();
    byId("instruction").textContent = draft
      ? "沿车道边缘依次点击，最后选择“完成 mask”。"
      : state.mode === "point" ? "点击画面添加标定点，也可输入像素坐标。"
      : "放大可滚动画面。选择点选模式或新建车道开始标注。";
    if (draft) byId("vertex-count").textContent = `${draft.polygon.length} 个顶点（至少 3 个）`;
  }

  function action(text, label, callback) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.setAttribute("aria-label", label);
    button.disabled = !available();
    button.addEventListener("click", callback);
    return button;
  }

  function render() {
    displayControls();
    draw();
    const { lanes, points } = state.annotations;
    byId("lane-empty").hidden = Boolean(lanes.length || state.draft);
    byId("lanes").replaceChildren(...lanes.map(lane => {
      const li = document.createElement("li");
      const button = action(lane.name, `选择车道 ${lane.name}`, () => {
        state.lane = state.lane === lane.id ? null : lane.id;
        for (const item of byId("lanes").querySelectorAll("button")) {
          item.setAttribute("aria-pressed", item.dataset.lane === state.lane);
        }
        displayControls();
        draw();
      });
      button.setAttribute("aria-pressed", lane.id === state.lane);
      button.dataset.lane = lane.id;
      const title = document.createElement("span");
      title.textContent = lane.name;
      const count = document.createElement("span");
      count.textContent = `${lane.polygon.length} 顶点`;
      button.replaceChildren(title, count);
      li.append(button);
      return li;
    }));
    byId("point-count").textContent = points.length >= 6 ? String(points.length) : `${points.length} / 6`;
    const body = byId("points");
    body.replaceChildren();
    if (!points.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = 4;
      cell.className = "muted";
      cell.textContent = "尚未添加标定点";
    }
    for (const point of points) {
      const row = body.insertRow();
      row.classList.toggle("selected", point.id === state.point);
      for (const value of [point.id, point.x, point.y]) row.insertCell().textContent = value;
      row.insertCell().append(
        action("编辑", `编辑 ${point.id}`, () => editPoint(point)),
        action("删除", `删除 ${point.id}`, () => {
          state.point = null;
          updatePoints(points.filter(item => item.id !== point.id));
          byId("undo-point").focus();
          note(`已删除 ${point.id}。可撤销点操作。`);
        }),
      );
    }
  }

  function updatePoints(points) {
    state.pointHistory.push(state.annotations.points);
    state.annotations.points = points;
    render();
  }

  function nextId(prefix, list) {
    const max = list.reduce((highest, item) => {
      const number = item.id.startsWith(prefix) ? Number(item.id.slice(prefix.length)) : 0;
      return Number.isSafeInteger(number) ? Math.max(highest, number) : highest;
    }, 0);
    return `${prefix}${max + 1}`;
  }

  function append(point) {
    if (!drawing()) return false;
    if (!inFrame(point, state.session.frame_size)) {
      note("请输入原图范围内的 X、Y 像素坐标。", true);
      return false;
    }
    note("");
    if (state.draft) {
      const polygon = state.draft.polygon;
      if (polygon.length >= 64 || polygon.some(([x, y]) => x === point[0] && y === point[1])) {
        note("顶点不能重复，每个轮廓最多 64 个顶点。", true);
        return false;
      }
      polygon.push(point);
      displayControls();
      draw();
    } else {
      const points = state.annotations.points;
      const id = nextId("P", points);
      state.point = id;
      updatePoints([...points, { id, x: point[0], y: point[1] }]);
      note(`已添加 ${id} · (${point.join(", ")}) px`);
    }
    return true;
  }

  function editPoint(point) {
    state.editing = point;
    state.point = point.id;
    draw();
    byId("edit-title").textContent = `编辑标定点 ${point.id}`;
    byId("edit-x").value = point.x;
    byId("edit-y").value = point.y;
    byId("edit-error").textContent = "";
    dialog.showModal();
    byId("edit-x").focus();
  }

  const fromPointer = event => state.session
    ? originalPixel(event.clientX, event.clientY, frame.getBoundingClientRect(), state.session.frame_size)
    : null;

  on("frame", "pointermove", event => {
    const point = fromPointer(event);
    byId("cursor").textContent = point ? `(${point.join(", ")}) px` : "—";
  });
  on("frame", "pointerleave", () => { byId("cursor").textContent = "—"; });
  on("frame", "click", event => {
    const point = fromPointer(event);
    if (point) append(point);
  });
  for (const [id, mode] of [["browse", "browse"], ["point-mode", "point"]]) {
    on(id, "click", () => {
      state.mode = mode;
      note("");
      displayControls();
    });
  }
  for (const button of zoomButtons) {
    button.addEventListener("click", () => {
      const before = frame.getBoundingClientRect();
      const view = viewport.getBoundingClientRect();
      const x = (view.left + viewport.clientWidth / 2 - before.left) / before.width;
      const y = (view.top + viewport.clientHeight / 2 - before.top) / before.height;
      state.zoom = button.dataset.zoom;
      resize();
      const after = frame.getBoundingClientRect();
      viewport.scrollLeft += after.left + x * after.width - view.left - viewport.clientWidth / 2;
      viewport.scrollTop += after.top + y * after.height - view.top - viewport.clientHeight / 2;
      displayControls();
    });
  }
  new ResizeObserver(resize).observe(viewport);

  on("new-lane", "click", () => {
    const lanes = state.annotations.lanes;
    let number = lanes.length + 1;
    while (lanes.some(lane => lane.name === `车道 ${number}`)) number += 1;
    state.draft = { id: nextId("lane-", lanes), name: `车道 ${number}`, polygon: [] };
    state.mode = "lane";
    byId("lane-name").value = state.draft.name;
    render();
    byId("lane-name").focus();
    byId("lane-name").select();
    note("");
  });
  on("lane-name", "input", event => { state.draft.name = event.target.value; });
  on("undo-vertex", "click", () => {
    state.draft.polygon.pop();
    note("");
    displayControls();
    draw();
  });
  on("cancel-lane", "click", () => {
    if (state.draft.polygon.length && !window.confirm("放弃正在绘制的车道草稿？")) return;
    state.draft = null;
    state.mode = "browse";
    render();
    byId("new-lane").focus();
    note("已取消车道草稿。");
  });
  on("finish-lane", "click", () => {
    const lane = state.draft;
    const name = lane.name.trim();
    if (!name || /[\p{C}\p{Z}]/u.test(name.replaceAll(" ", "")) ||
        state.annotations.lanes.some(item => item.name === name)) {
      note("请填写可见字符组成且未使用的车道名称。", true);
      byId("lane-name").focus();
      return;
    }
    const issue = laneIssue(lane.polygon);
    if (issue) {
      note(issue, true);
      return;
    }
    state.annotations.lanes.push({ ...lane, name });
    state.lane = lane.id;
    state.draft = null;
    state.mode = "browse";
    render();
    byId("new-lane").focus();
    note(`已完成 ${name}。保存标注后写入文件。`);
  });
  on("delete-lane", "click", () => {
    const lane = state.annotations.lanes.find(item => item.id === state.lane);
    if (!lane || !window.confirm(`删除「${lane.name}」的车道 mask？`)) return;
    state.annotations.lanes = state.annotations.lanes.filter(item => item.id !== lane.id);
    state.lane = null;
    render();
    byId("new-lane").focus();
    note(`已移除 ${lane.name}。保存标注后写入文件。`);
  });
  on("coordinate-form", "submit", event => {
    event.preventDefault();
    if (append([byId("input-x").valueAsNumber, byId("input-y").valueAsNumber])) {
      event.target.reset();
      byId("input-x").focus();
    }
  });
  on("undo-point", "click", () => {
    state.annotations.points = state.pointHistory.pop();
    state.point = null;
    render();
    note("已撤销最近一次标定点操作。");
  });
  on("cancel-edit", "click", () => dialog.close());
  on("edit-form", "submit", event => {
    event.preventDefault();
    const point = [byId("edit-x").valueAsNumber, byId("edit-y").valueAsNumber];
    if (!inFrame(point, state.session.frame_size)) {
      byId("edit-error").textContent = "请输入原图范围内的 X、Y 像素坐标。";
      return;
    }
    const id = state.editing.id;
    updatePoints(state.annotations.points.map(item => item.id === id ? { id, x: point[0], y: point[1] } : item));
    dialog.close();
    byId("undo-point").focus();
    note(`已更新 ${id} 的像素坐标。`);
  });

  on("reload", "click", () => window.location.reload());
  window.addEventListener("beforeunload", event => {
    if (dirty() || state.draft || dialog.open) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  on("export", "click", () => {
    const { camera_id, frame_size, image_sha256, captured_at, fetched_at, source_kind,
      source_geometry, source_crs, target_crs, revision, saved_at } = state.session;
    const record = {
      camera_id, frame_size, image_sha256, captured_at, fetched_at, source_kind, source_geometry,
      source_crs, target_crs, revision, saved_at, has_unsaved_changes: dirty(), annotations: state.annotations,
    };
    const file = new Blob([`${JSON.stringify(record, null, 2)}\n`], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = `camera-${camera_id}-annotations.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  on("save", "click", async () => {
    state.busy = true;
    render();
    note("");
    try {
      const response = await fetch("./api/annotations", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Calibration-Camera": state.session.camera_id,
        },
        body: JSON.stringify({
          image_sha256: state.session.image_sha256,
          revision: state.session.revision,
          annotations: state.annotations,
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        state.conflict = response.status === 409;
        throw new Error(state.conflict ? "原图或保存版本已变化。请先导出当前标注，再重新加载核对。" : result.error);
      }
      Object.assign(state.session, result);
      state.saved = JSON.stringify(state.annotations);
      note(`标注已保存 · 版本 ${result.revision} · ${timeLabel(result.saved_at)}`);
    } catch (error) {
      note(`保存失败：${error.message || "请重试"}`, true);
    } finally {
      state.busy = false;
      render();
    }
  });

  async function load() {
    let imageUrl;
    try {
      const response = await fetch("./api/session", { cache: "no-store" });
      const session = await response.json();
      if (!response.ok) throw new Error(session.error);
      const [width, height] = session.frame_size;
      if (!isCameraId(session.camera_id) || ![width, height].every(n => Number.isInteger(n) && n > 0)) {
        throw new Error("相机编号或原图尺寸无效。");
      }
      const imageResponse = await fetch("./frame.jpg", { cache: "no-store" });
      if (!imageResponse.ok) throw new Error("无法读取原始帧。");
      const image = await imageResponse.blob();
      const bytes = await crypto.subtle.digest("SHA-256", await image.arrayBuffer());
      const digest = Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join("");
      if (digest !== session.image_sha256) throw new Error("原图与标注会话不匹配，请重新加载。");
      imageUrl = URL.createObjectURL(image);
      const decoded = new Image();
      decoded.src = imageUrl;
      await decoded.decode();
      if (decoded.naturalWidth !== width || decoded.naturalHeight !== height) {
        throw new Error("原图解码尺寸与会话记录不一致。");
      }
      frame.setAttribute("viewBox", `0 0 ${width} ${height}`);
      const picture = byId("frame-image");
      picture.setAttribute("width", width);
      picture.setAttribute("height", height);
      picture.setAttribute("href", imageUrl);
      state.session = session;
      state.annotations = session.annotations;
      state.saved = JSON.stringify(state.annotations);
      const camera = `相机 ${session.camera_id}`;
      byId("camera").textContent = camera;
      document.title = `${camera} · 路面标注`;
      frame.setAttribute("aria-label", `${camera}的原始帧，叠加车道 mask 和标定点`);
      const timestamp = session.captured_at ? `采集于 ${timeLabel(session.captured_at)}`
        : session.fetched_at ? `取得于 ${timeLabel(session.fetched_at)}` : "";
      byId("frame-info").textContent = [`原图 ${width} × ${height} px`, timestamp && `${timestamp}（香港时间）`]
        .filter(Boolean).join(" · ");
      byId("frame-placeholder").hidden = true;
      frame.removeAttribute("hidden");
      resize();
      render();
    } catch (error) {
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      byId("save-state").textContent = "加载失败";
      byId("frame-info").textContent = "原始帧尚未就绪";
      byId("frame-placeholder").textContent = "请重新加载";
      note(error.message || "无法加载标注会话。", true);
    }
  }
  load();
}

if (typeof document !== "undefined") startEditor();
