// Shared by the desktop dialog and the self-contained offline download.
// No imports, network requests, browser storage or access to a local folder.
export function mountPowerAutomate(root, kit, options = {}) {
  const el = (id) => root.querySelector("#" + id);
  const defaultFolder = "/Nortivation-Inbox";
  const base = "Nortivation-Outlook-OneDrive";
  const arrow =
    '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></svg>';
  const portal = "https://make.powerautomate.com/";
  const app = Boolean(options.controls);
  const initial = options.language?.startsWith("zh") ? "zh-Hans" : "en";
  root.classList.add("flowKit");

  function render(lang) {
    const zh = lang === "zh-Hans";
    const t = (en, cn) => (zh ? cn : en);
    // Preserve in-progress edits across language changes, never interpolate them into markup.
    const old = el("folder") && {
      path: el("folder").value,
      addresses: el("senders").value,
      all: el("all").checked,
      alternative: el("alternatives").open,
      manual: el("manual").open,
    };
    root.lang = lang;
    if (app) {
      options.onLanguage?.(lang);
    } else {
      document.documentElement.lang = lang;
      document.title = t("Outlook mail sync", "设置 Outlook 邮件同步") + " · Nortivation";
      document.querySelector("#localOnly").textContent = t("Offline setup", "本地生成");
    }
    root.innerHTML = `
      <div class="flowBar">
        <div class="flowRoute" aria-label="Outlook to OneDrive">
          <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="#2472db"><rect x="1" y="4" width="22" height="16" rx="4"/><path d="m2 7 10 7 10-7" fill="none" stroke="#fff" stroke-width="1.7"/></svg>
          Outlook <span aria-hidden="true">→</span>
          <svg aria-hidden="true" width="25" height="25" viewBox="0 0 24 24"><path d="M7 18H5a5 5 0 0 1-1-9.9A7.3 7.3 0 0 1 17.8 9 5 5 0 1 1 19 18Z" fill="#2075cd"/><path d="m4 8.1 15 4L22 17a5 5 0 0 1-3 1H5a5 5 0 0 1-1-9.9Z" fill="#3295df"/></svg>
          OneDrive
        </div>
        ${app ? `<button type="button" id="offline" class="flowText">${arrow}${t("Save offline tool (.html)", "保存离线配置工具 (.html)")}</button>` : ""}
        <div class="flowLanguages" role="group" aria-label="${t("Setup language", "配置语言")}">
          <button type="button" lang="en" data-lang="en" aria-pressed="${!zh}">English</button>
          <button type="button" lang="zh-Hans" data-lang="zh-Hans" aria-pressed="${zh}">中文</button>
        </div>
      </div>
      ${app ? "" : `<h1>${t("Sync Outlook mail with Nortivation", "把 Outlook 课程邮件同步到 Nortivation")}</h1>`}
      <p class="flowIntro">${t("Save new Inbox mail as .eml files with your school account. The flow skips mail marked as having attachments.", "用学校账号将收件箱新邮件自动保存为 .eml 文件。只需导入一个流程。仅保存 Outlook 明确标为无附件的邮件。")}</p>
      <div class="flowGrid">
        <section class="flowBox" aria-labelledby="flowCreate">
          <h3 id="flowCreate">${t("Customize your flow", "配置同步流程")}<span>Legacy</span></h3>
          <form id="setup" autocomplete="off" novalidate>
            <label for="folder">${t("School OneDrive folder", "学校 OneDrive 文件夹")}</label>
            <input id="folder" type="text" value="${defaultFolder}" spellcheck="false" autocapitalize="off" aria-describedby="folder-hint" required>
            <p id="folder-hint">${t("Create this private folder in OneDrive first. Use a cloud path like /Class/Mail.", "请先在学校 OneDrive 建好私人目录，填写云端路径，例如 /课程/通知。")}</p>
            <fieldset>
              <legend>${t("Which senders to include", "选择发件人范围")}</legend>
              <div class="flowRadios">
                <label><input type="radio" name="scope" id="some" value="some" checked>${t("Specific senders", "仅指定发件人")}</label>
                <label><input type="radio" name="scope" id="all" value="all">${t("All senders", "所有发件人")}</label>
              </div>
              <div id="limited">
                <textarea id="senders" aria-label="${t("Sender addresses", "发件人邮箱")}" aria-describedby="sender-hint" spellcheck="false" autocapitalize="off" rows="2" placeholder="professor@campus.example&#10;ta@campus.example" required></textarea>
                <p id="sender-hint">${t("Use one email address per line or separate with semicolons. Try your own school address first.", "每行一个完整邮箱，也可用分号分隔。首次可先填自己的学校邮箱测试。")}</p>
              </div>
              <p class="flowWarning" id="broad" hidden>${t("This will copy eligible personal mail as well as course notices. Check school policy and use an unshared folder.", "也会保存与课程无关的私人邮件。请确认学校允许，并使用未共享的专用目录。")}</p>
            </fieldset>
            <button class="flowPrimary" type="submit" id="save">${arrow}${t("Download flow ZIP", "下载流程 ZIP")}</button>
            <p id="status" role="status" aria-live="polite"></p>
            <p class="flowPrivacy">${t("Generated in this browser. The ZIP includes your settings. Keep it private.", "在当前浏览器内生成。ZIP 含所填信息，请妥善保管。")}</p>
          </form>
          <div class="flowExtras">
            <details id="alternatives">
              <summary>${t("Original templates · Legacy & Solutions", "通用模板 · Legacy 和 Solutions")}</summary>
              <p class="flowWarning">${t("These two downloads use all senders and ignore the form above. Import only one. Use the custom ZIP above to limit senders.", "两个通用包都不限发件人，不包含上方表单的设置。只导入一个。要在导入前限定发件人，请使用上方自定义 ZIP。")}</p>
              <div class="flowFile">
                <div><b>Import Package (Legacy)</b><p>${t("First create /Nortivation-Inbox. Use the Legacy import steps. To change the folder, edit Create file → Folder Path.", "先建好 /Nortivation-Inbox，再按 Legacy 步骤导入。要更换目录，请编辑 Create file → Folder Path。")}</p></div>
                <button class="flowLink" id="standard" type="button">${arrow}Legacy ZIP</button>
              </div>
              <div class="flowFile">
                <div><b>Solutions → Import solution</b><p>${t("For schools requiring Dataverse. Bind both connections, set Nortivation OneDrive folder to your cloud path and check From before enabling. Avoid replacing a shared solution.", "适用于学校要求使用 Dataverse 的情况。绑定两个连接，在 Nortivation OneDrive folder 填云端路径，启用前检查 From。请避免覆盖共享解决方案。")}</p></div>
                <button class="flowLink" id="solution" type="button">${arrow}Solutions ZIP</button>
              </div>
            </details>
          </div>
        </section>
        <section class="flowHelp" aria-labelledby="flowConnect">
          <h3 id="flowConnect">${t("Import and connect", "导入与连接")}</h3>
          <ol class="flowSteps">
            <li><b>${t("Upload the ZIP without extracting it", "直接上传 ZIP，无需解压")}</b>
              <p>${t("Sign in with your school account. Choose", "使用学校账号登录，选择")} <strong>My flows → Import → Import Package (Legacy)</strong> ${t("and select", "并选")} <strong>Create as new</strong>${t(".", "。")}</p>
              <a class="flowLink" href="${portal}" target="_blank" rel="noopener noreferrer">${t("Open Power Automate", "打开 Power Automate")} <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 18 18 6M7 6h11v11"/></svg></a>
            </li>
            <li><b>${t("Bind both school connections", "确认两个学校连接")}</b>
              <p>${t("In Related Resources, connect Office 365 Outlook and OneDrive for Business with the same school account. Import and check the flow is on.", "在 Related Resources 里用同一学校账号绑定 Office 365 Outlook 和 OneDrive for Business。点 Import 并确认流程已开启。")}</p>
            </li>
            <li><b>${t("Choose the same folder on this computer", "在电脑上选择同一文件夹")}</b>
              <p>${t("Sync it with OneDrive and choose “Always keep on this device”.", "用 OneDrive 同步文件夹，选择“始终保留在此设备上”。")}
              ${app ? "" : t("Open Nortivation 0.14.0 or later and go to Settings → Outlook · Course mail → Choose OneDrive folder.", "在 Nortivation 0.14.0 或更高版本打开 Settings → Outlook · Course mail → Choose OneDrive folder。")}
              ${options.connected ? t("If you already selected this folder, keep the current connection.", "如已选好同一目录，可保留当前连接。") : t("Select the local folder and confirm Start folder sync.", "选择本机目录，点 Start folder sync。")}</p>
              ${app ? options.controls(zh) : ""}
            </li>
            <li><b>${t("Test with a new message", "测试一封新邮件")}</b>
              <p>${t("Send a test from an allowed address without attachments. Check the .eml file and Notifications → Review.", "从允许的地址发送无附件测试邮件。确认出现 .eml 文件后，到 Notifications → Review 核对建议。")}</p>
              <p class="flowSample" lang="en">Assignment 99 is due tomorrow at 5 pm.</p>
            </li>
          </ol>
        </section>
      </div>
      <div class="flowExtras">
        <details id="manual" class="mailGuide">
          <summary>${t("Manual setup and troubleshooting", "手动搭建与排查")}</summary>
          <p>${t("If you imported a ZIP, skip manual setup. If imports are unavailable, ask school IT which features you may use.", "导入 ZIP 后无需再手动搭建。若没有导入权限，请先向学校 IT 确认可用功能。")}</p>
          <ol>
            <li>${t("In Power Automate, create an Automated cloud flow. Pick", "在 Power Automate 新建 Automated cloud flow。选择")} <b>Office 365 Outlook → When a new email arrives (V3)</b>. ${t("Select the actual receiving folder and set From to exact addresses separated by semicolons.", "选择实际收件目录，在 From 填完整邮箱，多个地址用分号分隔。")}</li>
            <li>${t("Use a Condition to continue only if Has Attachments is false. In that branch, add", "添加 Condition，仅在 Has Attachments 为 false 时继续。在此分支添加")} <b>Export email (V2)</b>. ${t("Use the trigger’s Message Id.", "选触发器的 Message Id。")}</li>
            <li>${t("Add", "添加")} <b>OneDrive for Business → Create file</b>. ${t("Select the private folder. For File Name, enter", "选私人目录。File Name 的表达式填")} <code>concat(guid(), '.eml')</code>. ${t("For File Content, choose the binary Body from Export email (V2). Save the flow.", "File Content 选 Export email (V2) 的二进制 Body。保存流程。")}</li>
          </ol>
          <p>${t("If no file appears, check the flow’s run history, the sender and the Outlook folder. Check OneDrive sync and local offline availability before using Check now. After testing, edit From to include only the intended senders.", "若未出现文件，检查流程运行历史、发件人和 Outlook 收件目录。确认 OneDrive 已同步且可离线打开后点 Check now。测试后把 From 改为实际需要的发件人。")}</p>
        </details>
      </div>
      <p class="flowFoot">${t("Full emails may include private headers and inline images. Follow school policy. To stop cloud copies, turn off the flow in Power Automate. Pausing Nortivation only pauses local checks.", "原始邮件可能包含收件人等私人信息和内嵌图片。请遵守学校政策。要停止云端保存，请在 Power Automate 中关闭流程。暂停 Nortivation 只会停止本机检查。")}</p>
    `;
    const folder = el("folder");
    const senders = el("senders");
    const status = el("status");
    if (old) {
      folder.value = old.path;
      senders.value = old.addresses;
      el(old.all ? "all" : "some").checked = true;
      el("alternatives").open = old.alternative;
      el("manual").open = old.manual;
    }
    root.querySelectorAll("[data-lang]").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.dataset.lang === lang) return;
        render(button.dataset.lang);
        root.querySelector('[aria-pressed="true"]').focus({ preventScroll: true });
      });
    });
    function updateScope() {
      const all = el("all").checked;
      el("limited").hidden = all;
      senders.disabled = all;
      el("broad").hidden = !all;
      status.textContent = "";
      for (const field of [folder, senders]) field.removeAttribute("aria-invalid");
    }
    el("setup").addEventListener("input", updateScope);
    updateScope();
    function errorAt(field, message) {
      status.dataset.error = "yes";
      status.textContent = message;
      field.setAttribute("aria-invalid", "true");
      field.focus();
    }
    function downloadOriginal(key) {
      const raw = Uint8Array.from(atob(kit[key]), (c) => c.charCodeAt(0));
      download(
        new Blob([raw], { type: "application/zip" }),
        base + (key === "solution" ? "-Solution" : "") + ".zip",
      );
    }
    el("standard").addEventListener("click", () => downloadOriginal("standard"));
    el("solution").addEventListener("click", () => downloadOriginal("solution"));
    if (app)
      el("offline").addEventListener("click", () => {
        // Only set the initial language on the pristine public tool, never copy form fields.
        const tool = kit.tool.replace('<html lang="zh-Hans">', '<html lang="' + lang + '">');
        download(
          new Blob([tool], { type: "text/html;charset=utf-8" }),
          "Nortivation-Power-Automate-" + (zh ? "ZH" : "EN") + ".html",
        );
      });
    el("setup").addEventListener("submit", (event) => {
      event.preventDefault();
      event.stopPropagation();
      const path = folder.value;
      if (!validPath(path)) {
        return errorAt(
          folder,
          t(
            "Enter a private cloud path starting with /, such as /Nortivation-Inbox. Check for an empty folder name, local path, URL or reserved characters.",
            "请填写以 / 开头的 OneDrive 私人目录，例如 /Nortivation-Inbox。请勿填写网址、电脑路径、空目录或保留名称。",
          ),
        );
      }
      const all = el("all").checked;
      const addresses = all
        ? []
        : [
            ...new Set(
              senders.value
                .split(/[;\n；]/)
                .map((x) => x.trim().toLowerCase())
                .filter(Boolean),
            ),
          ];
      if (!all && (!addresses.length || !addresses.every(validEmail))) {
        return errorAt(
          senders,
          t(
            "Enter at least one valid email address. Separate with semicolons or new lines. Omit display names and wildcards.",
            "请填写有效的完整邮箱，每行一个或用分号分隔。不要填写显示名、密码或通配符。",
          ),
        );
      }
      const files = JSON.parse(JSON.stringify(kit.legacy));
      const [flow] = files["Microsoft.Flow/flows/manifest.json"].flowAssets.assetPaths;
      const definition =
        files["Microsoft.Flow/flows/" + flow + "/definition.json"].properties.definition;
      const params = Object.values(definition.triggers)[0].inputs.parameters;
      if (!all) params.from = addresses.join(";");
      definition.actions.Without_attachments.actions.Create_file.inputs.parameters.folderPath =
        path;
      const scope = all ? "all senders" : "the configured senders";
      files["manifest.json"].details.description =
        "Copies new Inbox mail from " +
        scope +
        " as EML to the configured OneDrive folder. Skips messages marked as having attachments.";
      download(zip(files), base + "-Custom.zip");
      status.dataset.error = "no";
      const count = all
        ? t("All senders", "所有发件人")
        : addresses.length + t(addresses.length === 1 ? " sender" : " senders", " 个发件人");
      status.textContent =
        t("ZIP ready", "已生成 ZIP") +
        " · " +
        count +
        " → " +
        path +
        t(". Import it in Power Automate.", "。请在 Power Automate 中导入。");
    });
  }
  render(initial);

  function validPath(value) {
    if (!value.startsWith("/") || value.length > 350) return false;
    return value
      .slice(1)
      .split("/")
      .every(
        (part) =>
          part.length > 0 &&
          part.length <= 255 &&
          part.trim() === part &&
          !part.endsWith(".") &&
          !/[\x00-\x1f\x7f\\:*?"<>|{}\u202a-\u202e\u2066-\u2069]/.test(part) &&
          !/%[0-9a-f]{2}/i.test(part) &&
          !/^(?:\.lock|desktop\.ini|con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)/i.test(part) &&
          !/^~\$|_vti_/i.test(part),
      );
  }
  function validEmail(address) {
    const parts = address.split("@");
    if (parts.length !== 2 || address.length > 254) return false;
    const [local, domain] = parts;
    const labels = domain.split(".");
    return (
      local.length <= 64 &&
      /^[a-z0-9_+'-]+(?:\.[a-z0-9_+'-]+)*$/i.test(local) &&
      labels.length >= 2 &&
      /^[a-z]{2,63}$/i.test(labels[labels.length - 1]) &&
      labels.every((label) => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label))
    );
  }

  // A small uncompressed ZIP. Entry names are fixed by the template, never user input.
  function zip(files) {
    const encoder = new TextEncoder();
    const records = [];
    const directory = [];
    let offset = 0,
      size = 0;
    for (const [path, object] of Object.entries(files)) {
      const name = encoder.encode(path);
      const data = encoder.encode(JSON.stringify(object, null, 2));
      let crc = -1;
      for (const byte of data) {
        crc ^= byte;
        for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
      }
      const local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);
      local.setUint16(6, 0x800, true);
      local.setUint16(12, 0x5d9d, true);
      local.setUint32(14, ~crc, true);
      local.setUint32(18, data.length, true);
      local.setUint32(22, data.length, true);
      local.setUint16(26, name.length, true);
      const central = new DataView(new ArrayBuffer(46));
      central.setUint32(0, 0x02014b50, true);
      central.setUint16(4, 20, true);
      new Uint8Array(central.buffer).set(new Uint8Array(local.buffer, 4, 26), 6);
      central.setUint32(42, offset, true);
      directory.push(central, name);
      records.push(local, name, data);
      offset += 30 + name.length + data.length;
      size += 46 + name.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, directory.length / 2, true);
    end.setUint16(10, directory.length / 2, true);
    end.setUint32(12, size, true);
    end.setUint32(16, offset, true);
    return new Blob([...records, ...directory, end], { type: "application/zip" });
  }

  function download(blob, name) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
}
