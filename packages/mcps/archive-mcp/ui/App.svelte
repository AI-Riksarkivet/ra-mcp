<script lang="ts">
import { onMount } from "svelte";
import { App, applyHostFonts, type McpUiHostContext } from "@modelcontextprotocol/ext-apps";
import logoSvg from "./assets/riksarkivet-logo.svg?raw";

interface AgentRef { id: string; uri: string; name: string | null; reference_code: string | null; date: string | null }
interface ArchiveRef {
  id: string; title: string; reference_code: string | null; level: string | null;
  level_label: string | null; date: string | null; note: string | null; digitised: boolean;
}
interface Thumbnail { image_id: string; label: string | null; thumbnail_url: string; bildvisning_url: string }
interface ArchiveObject {
  id: string; uri: string; object_type: string; level: string | null; level_label: string | null;
  reference_code: string | null; extra_id: string | null; name: string | null; note: string | null;
  representation_types: string[]; manifest_url: string | null; title: string; digitised: boolean;
}
interface ObjectPage {
  object: ArchiveObject; title: string; date: string | null; ancestors: ArchiveRef[];
  creators: AgentRef[]; holding_archives: AgentRef[]; children: ArchiveRef[];
  children_total: number; children_offset: number; children_limit: number; children_sorted: boolean;
  thumbnails: Thumbnail[]; image_count: number | null;
  links: { sok: string; json_ld: string; rdf_xml: string; ead: string | null; manifest: string | null; bildvisning: string | null };
}

const REPRESENTATION_LABELS: Record<string, string> = {
  Analog: "Analog (fysisk)",
  Image: "Digitaliserad (bilder)",
  Digital: "Digital",
};

let app = $state<App | null>(null);
let hostContext = $state<McpUiHostContext | undefined>();
let page = $state<ObjectPage | null>(null);
let error = $state<string | null>(null);
let loading = $state(false);
let busyText = $state("Hämtar…");
let busyTop = $state(24);
let mainEl = $state<HTMLElement | undefined>();
let lastPointerY: number | null = null;
// Pages navigated away from: the object and the contents page (offset) that was shown.
interface HistoryEntry { id: string; childrenOffset: number }
let history = $state<HistoryEntry[]>([]);
let noteExpanded = $state(false);

// The logo is inlined twice (header + footer): give each copy its own clipPath id and
// let the wordmark follow the surrounding text colour.
function logo(suffix: string): string {
  return logoSvg
    .replaceAll('fill="black"', 'fill="currentColor"')
    .replaceAll("clip0_6047_22827", `ra-logo-clip-${suffix}`)
    .replace("<svg ", '<svg role="img" aria-label="Riksarkivet" ');
}
const headerLogo = logo("header");
const footerLogo = logo("footer");

function openExternal(url: string | null | undefined) {
  if (!url) return;
  if (app?.getHostCapabilities()?.openLinks) {
    app.openLink({ url }).catch(() => window.open(url, "_blank", "noopener"));
  } else {
    window.open(url, "_blank", "noopener");
  }
}

function onLinkClick(e: MouseEvent) {
  const a = (e.target as HTMLElement).closest("a[data-external]") as HTMLAnchorElement | null;
  if (!a) return;
  e.preventDefault();
  openExternal(a.href);
}

function showPage(next: ObjectPage, pushHistory: boolean) {
  if (pushHistory && page && page.object.id !== next.object.id) {
    history.push({ id: page.object.id, childrenOffset: page.children_offset });
  }
  if (!page || page.object.id !== next.object.id) noteExpanded = false;
  page = next;
  error = null;
  sendContext(next);
}

// Place the busy indicator next to what was activated (pointer position, or the focused
// element for keyboard use): the iframe is as tall as the page, so a fixed spot could be
// off-screen in the host's scroll view.
function anchorBusyIndicator() {
  if (!mainEl) return;
  const mainTop = mainEl.getBoundingClientRect().top;
  const focused = document.activeElement as HTMLElement | null;
  const y = lastPointerY ?? (focused && mainEl.contains(focused) ? focused.getBoundingClientRect().top : mainTop + 24);
  lastPointerY = null;
  busyTop = Math.max(12, y - mainTop - 18);
}

/** Load an object (or another contents page) in place. Resolves true when the page was shown. */
async function load(identifier: string, childrenOffset = 0, pushHistory = true, label = "Hämtar…"): Promise<boolean> {
  if (!app || loading) return false;
  anchorBusyIndicator();
  busyText = label;
  loading = true;
  try {
    const result = await app.callServerTool({
      name: "load_archive_object",
      arguments: { identifier, children_offset: childrenOffset },
    });
    const sc = result.structuredContent as ObjectPage | undefined;
    if (sc?.object) {
      showPage(sc, pushHistory);
      return true;
    }
    error = result.content?.map((c: any) => ("text" in c ? c.text : "")).join(" ") || "Kunde inte hämta objektet.";
    return false;
  } catch (err: any) {
    error = err?.message ?? String(err);
    return false;
  } finally {
    loading = false;
  }
}

async function goBack() {
  const prev = history.at(-1);
  if (!prev || loading) return;
  // Drop the entry only once the previous page is shown, so a failed load can be retried.
  if (await load(prev.id, prev.childrenOffset, false, "Går tillbaka…")) history.pop();
}

async function sendContext(p: ObjectPage) {
  if (!app?.getHostCapabilities()?.updateModelContext) return;
  const o = p.object;
  const lines = [
    `Object page shown to the user: ${p.title} (${o.level_label ?? o.level ?? "arkivenhet"})`,
    `Reference code: ${o.reference_code ?? "-"} · object id: ${o.id} · date: ${p.date ?? "-"}`,
  ];
  if (p.ancestors.length) lines.push(`Part of: ${p.ancestors.map(a => `${a.title} (${a.reference_code ?? a.id})`).join(" > ")}`);
  if (p.children_total) lines.push(`Contents: ${p.children_total} units`);
  try {
    await app.updateModelContext({ content: [{ type: "text", text: lines.join("\n") }] });
  } catch (e) {
    console.error("[updateModelContext]", e);
  }
}

const childrenEnd = $derived(page ? page.children_offset + page.children.length : 0);
const hasPrev = $derived(!!page && page.children_offset > 0);
const hasNext = $derived(!!page && childrenEnd < page.children_total);

$effect(() => {
  if (hostContext?.styles?.css?.fonts) applyHostFonts(hostContext.styles.css.fonts);
});

onMount(async () => {
  const instance = new App(
    { name: "Riksarkivet Object Page", version: "1.0.0" },
    { availableDisplayModes: ["inline"] },
    { autoResize: true },
  );
  instance.ontoolinput = () => { loading = true; error = null; };
  instance.ontoolresult = (result) => {
    loading = false;
    const sc = result.structuredContent as ObjectPage | undefined;
    if (result.isError || !sc?.object) {
      error = result.content?.map((c: any) => ("text" in c ? c.text : "")).join(" ") || "Objektet hittades inte.";
      return;
    }
    history = [];
    showPage(sc, false);
  };
  instance.ontoolcancelled = () => { loading = false; };
  instance.onerror = (err) => { console.error("App error:", err); error = err.message; };
  instance.onhostcontextchanged = (params) => { hostContext = { ...hostContext, ...params }; };
  await instance.connect();
  app = instance;
  hostContext = instance.getHostContext();
});
</script>

<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="ra-page" onclick={onLinkClick}>
  <header class="site-header">
    <a class="logo" href="https://riksarkivet.se" data-external aria-label="Riksarkivet">{@html headerLogo}</a>
    <nav class="header-nav">
      <a href="https://sok.riksarkivet.se" data-external>Sök i arkiven</a>
      <a href="https://riksarkivet.se/om-riksarkivet" data-external>Om Riksarkivet</a>
    </nav>
  </header>

  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <main
    bind:this={mainEl}
    aria-busy={loading}
    onpointerdowncapture={(e) => { lastPointerY = e.clientY; }}
    onkeydowncapture={() => { lastPointerY = null; }}
  >
    <div class="content" class:dimmed={loading && page} inert={loading && !!page}>
    {#if error && !page}
      <div class="state error" role="alert">{error}</div>
    {:else if !page}
      <div class="state"><span class="spinner" aria-hidden="true"></span>Hämtar arkivinformation…</div>
    {:else}
      {@const o = page.object}
      <nav class="breadcrumbs" aria-label="Arkivhierarki">
        {#if history.length}
          <button class="back" onclick={goBack} title="Tillbaka">← Tillbaka</button>
        {/if}
        <ol>
          {#each page.ancestors as a}
            <li><button class="crumb" onclick={() => load(a.id, 0, true, `Hämtar ${a.title}…`)} title={a.reference_code ?? ""}>{a.title}</button></li>
          {/each}
          <li aria-current="page">{page.title}</li>
        </ol>
      </nav>

      {#if error}<div class="inline-error" role="alert">{error}</div>{/if}

      <section class="title-block">
        {#if o.level_label}<p class="eyebrow">{o.level_label}</p>{/if}
        <h1>{page.title}</h1>
        <p class="subtitle">
          {#if o.reference_code}<span class="refcode">{o.reference_code}</span>{/if}
          {#if page.date}<span class="sep">·</span><span>{page.date}</span>{/if}
          {#if o.digitised}<span class="badge">Digitaliserad</span>{/if}
        </p>
      </section>

      <section class="panel">
        <h2>Uppgifter</h2>
        <dl class="meta">
          <dt>Titel</dt><dd>{page.title}</dd>
          {#if o.reference_code}<dt>Referenskod</dt><dd class="refcode">{o.reference_code}</dd>{/if}
          {#if o.level_label}<dt>Nivå</dt><dd>{o.level_label}</dd>{/if}
          {#if page.date}<dt>Datering</dt><dd>{page.date}</dd>{/if}
          {#if page.creators.length}
            <dt>Arkivbildare</dt>
            <dd>
              {#each page.creators as c, i}{#if i}<br />{/if}{c.name ?? c.id}{#if c.reference_code}{" "}<span class="muted">({c.reference_code})</span>{/if}{/each}
            </dd>
          {/if}
          {#if page.holding_archives.length}
            <dt>Arkivinstitution</dt>
            <dd>{#each page.holding_archives as h, i}{#if i}<br />{/if}{h.name ?? h.id}{/each}</dd>
          {/if}
          {#if page.ancestors.length}
            <dt>Ingår i</dt>
            <dd>
              {#each page.ancestors as a, i}
                {#if i}<span class="muted">{" › "}</span>{/if}<button class="link" onclick={() => load(a.id, 0, true, `Hämtar ${a.title}…`)}>{a.title}</button>
              {/each}
            </dd>
          {/if}
          {#if o.extra_id && o.extra_id !== o.reference_code?.split("/").pop()}
            <dt>Signum</dt><dd>{o.extra_id}</dd>
          {/if}
          {#if o.representation_types.length}
            <dt>Form</dt><dd>{o.representation_types.map(r => REPRESENTATION_LABELS[r] ?? r).join(", ")}</dd>
          {/if}
          {#if page.image_count}
            <dt>Omfång</dt><dd>{page.image_count} bilder</dd>
          {/if}
          {#if o.note}
            <dt>Anmärkning</dt>
            <dd>
              <div class="note" class:clamped={!noteExpanded && o.note.length > 400}>{o.note}</div>
              {#if o.note.length > 400}
                <button class="link small" onclick={() => (noteExpanded = !noteExpanded)}>{noteExpanded ? "Visa mindre" : "Visa mer"}</button>
              {/if}
            </dd>
          {/if}
        </dl>
      </section>

      {#if page.thumbnails.length}
        <section class="panel">
          <div class="panel-head">
            <h2>Bilder {#if page.image_count}<span class="count">({page.image_count})</span>{/if}</h2>
            {#if page.links.bildvisning}
              <a class="button" href={page.links.bildvisning} data-external>Visa i bildvisningen ↗</a>
            {/if}
          </div>
          <ul class="thumbs">
            {#each page.thumbnails as t}
              <li>
                <a href={t.bildvisning_url || page.links.bildvisning} data-external title={t.image_id}>
                  <img src={t.thumbnail_url} alt={t.label ?? t.image_id} loading="lazy" />
                  <span>{t.label ?? t.image_id}</span>
                </a>
              </li>
            {/each}
          </ul>
        </section>
      {/if}

      {#if page.children_total}
        <section class="panel">
          <div class="panel-head">
            <h2>Innehåll <span class="count">({page.children_total})</span></h2>
            {#if !page.children_sorted}<span class="muted small">Visas i den ordning API:et levererar</span>{/if}
          </div>
          <table class="contents">
            <thead>
              <tr><th>Referenskod</th><th>Titel</th><th>Datering</th><th class="badge-col"><span class="sr-only">Status</span></th></tr>
            </thead>
            <tbody>
              {#each page.children as c}
                <tr onclick={() => load(c.id, 0, true, `Hämtar ${c.title}…`)} title={c.note ?? ""}>
                  <td class="refcode">{c.reference_code ?? "—"}</td>
                  <td>
                    <button class="link" onclick={(e) => { e.stopPropagation(); load(c.id, 0, true, `Hämtar ${c.title}…`); }}>{c.title}</button>
                    {#if c.note && c.note !== c.title}<div class="row-note">{c.note}</div>{/if}
                  </td>
                  <td class="nowrap">{c.date ?? ""}</td>
                  <td class="badge-col">{#if c.digitised}<span class="badge">Digitaliserad</span>{/if}</td>
                </tr>
              {/each}
            </tbody>
          </table>
          {#if hasPrev || hasNext}
            <div class="pager">
              <button disabled={!hasPrev || loading} onclick={() => load(o.id, Math.max(0, page!.children_offset - page!.children_limit), false, "Hämtar innehåll…")}>‹ Föregående</button>
              <span>{page.children_offset + 1}–{childrenEnd} av {page.children_total}</span>
              <button disabled={!hasNext || loading} onclick={() => load(o.id, childrenEnd, false, "Hämtar innehåll…")}>Nästa ›</button>
            </div>
          {/if}
        </section>
      {/if}

      <section class="links">
        <a class="button primary" href={page.links.sok} data-external>Visa i Riksarkivets söktjänst ↗</a>
        <span class="formats">
          Metadata:
          <a href={page.links.json_ld} data-external>JSON-LD</a>
          <a href={page.links.rdf_xml} data-external>RDF/XML</a>
          {#if page.links.ead}<a href={page.links.ead} data-external>EAD</a>{/if}
          {#if page.links.manifest}<a href={page.links.manifest} data-external>IIIF</a>{/if}
        </span>
      </section>
    {/if}
    </div>
    {#if loading && page}
      <div class="loading-bar" aria-hidden="true"></div>
      <div class="busy-overlay">
        <div class="busy-pill" role="status" style:top="{busyTop}px"><span class="spinner" aria-hidden="true"></span><span class="busy-text">{busyText}</span></div>
      </div>
    {/if}
  </main>

  <footer class="site-footer">
    <div class="footer-grid">
      <div class="footer-col about">
        <a class="logo" href="https://riksarkivet.se" data-external aria-label="Riksarkivet">{@html footerLogo}</a>
        <p>Riksarkivet bevarar samhällets arkivinformation för framtida generationer och ser till att den kan användas.</p>
      </div>
      <div class="footer-col">
        <h3>Kontakt</h3>
        <p>Riksarkivet<br />Box 7223<br />187 13 Täby</p>
      </div>
      <div class="footer-col">
        <h3>Riksarkivet</h3>
        <ul>
          <li><a href="https://riksarkivet.se/om-riksarkivet" data-external>Om Riksarkivet</a></li>
          <li><a href="https://sok.riksarkivet.se" data-external>Sök i arkiven</a></li>
        </ul>
      </div>
    </div>
    <div class="footer-bottom">
      <span>Metadata hämtad direkt från Riksarkivets öppna API, <a href="https://data.riksarkivet.se/api/version" data-external>data.riksarkivet.se</a></span>
    </div>
  </footer>
</div>

<style>
  .ra-page {
    --ra-ink: #1d1d1b;
    --ra-muted: #5f5f5c;
    --ra-line: #dcdcd7;
    --ra-soft: #f4f3ef;
    --ra-link: #005c99;
    --ra-yellow: #ffe100;
    --ra-dark: #1d1d1b;
    background: #fff;
    color: var(--ra-ink);
    font-family: var(--font-sans, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif);
    font-size: 15px;
    line-height: 1.5;
    border: 1px solid var(--ra-line);
    border-radius: 6px;
    overflow: hidden;
  }

  /* Header */
  .site-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.9rem 1.5rem;
    border-bottom: 1px solid var(--ra-line);
    color: var(--ra-ink);
  }
  .logo { display: inline-flex; color: inherit; line-height: 0; }
  .site-header .logo :global(svg) { height: 40px; width: auto; }
  .header-nav { display: flex; gap: 1.25rem; font-size: 0.85rem; }
  .header-nav a { color: var(--ra-ink); text-decoration: none; font-weight: 500; }
  .header-nav a:hover { text-decoration: underline; text-underline-offset: 3px; }

  main { position: relative; padding: 1.25rem 1.5rem 1.5rem; }
  .content { transition: opacity 0.15s; }
  .content.dimmed { opacity: 0.45; }
  /* Covers main while a load runs: blocks clicks; .content is also inert for keyboard input. */
  .busy-overlay { position: absolute; inset: 0; z-index: 5; cursor: progress; }
  .busy-pill {
    position: absolute; left: 50%; transform: translateX(-50%);
    display: inline-flex; align-items: center; gap: 0.55rem;
    background: #fff; color: var(--ra-ink); border: 1px solid var(--ra-line); border-left: 4px solid var(--ra-yellow);
    box-shadow: 0 4px 16px rgb(0 0 0 / 0.14); border-radius: 4px; padding: 0.5rem 0.9rem; font-size: 0.88rem; font-weight: 600;
    white-space: nowrap; opacity: 0; animation: busy-in 0.15s ease-out 0.2s forwards;
  }
  .busy-pill .spinner { flex-shrink: 0; }
  .busy-text { max-width: min(60vw, 420px); overflow: hidden; text-overflow: ellipsis; }
  @keyframes busy-in { to { opacity: 1; } }

  .state { display: flex; align-items: center; justify-content: center; gap: 0.6rem; min-height: 160px; color: var(--ra-muted); }
  .state.error, .inline-error { color: #b42318; }
  .inline-error { background: #fef3f2; border: 1px solid #fecdca; padding: 0.5rem 0.75rem; border-radius: 4px; margin-bottom: 1rem; font-size: 0.9rem; }
  .spinner { width: 18px; height: 18px; border: 2px solid var(--ra-line); border-top-color: var(--ra-ink); border-radius: 50%; animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .loading-bar { position: absolute; top: 0; left: 0; height: 3px; width: 40%; background: var(--ra-yellow); animation: slide 1s ease-in-out infinite; }
  @keyframes slide { 0% { left: -40%; } 100% { left: 100%; } }

  /* Breadcrumbs */
  .breadcrumbs { display: flex; align-items: center; gap: 0.75rem; font-size: 0.82rem; margin-bottom: 1.25rem; flex-wrap: wrap; }
  .breadcrumbs ol { display: flex; flex-wrap: wrap; list-style: none; padding: 0; margin: 0; }
  .breadcrumbs li { display: flex; align-items: center; color: var(--ra-muted); }
  .breadcrumbs li + li::before { content: "›"; margin: 0 0.45rem; color: #9a9a95; }
  .breadcrumbs li[aria-current] { color: var(--ra-ink); font-weight: 600; }
  .crumb, .link { background: none; border: none; padding: 0; font: inherit; color: var(--ra-link); cursor: pointer; text-align: left; }
  .crumb:hover, .link:hover { text-decoration: underline; text-underline-offset: 2px; }
  .back { font: inherit; font-size: 0.8rem; background: var(--ra-soft); border: 1px solid var(--ra-line); border-radius: 3px; padding: 0.15rem 0.55rem; cursor: pointer; color: var(--ra-ink); }

  /* Title */
  .title-block { margin-bottom: 1.25rem; }
  .eyebrow { margin: 0 0 0.2rem; font-size: 0.75rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ra-muted); }
  h1 { margin: 0 0 0.35rem; font-family: Georgia, "Times New Roman", serif; font-size: 1.75rem; line-height: 1.2; font-weight: 700; }
  .subtitle { display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem; margin: 0; color: var(--ra-muted); font-size: 0.9rem; }
  .sep { color: #a4a4a0; }
  .badge { margin-left: 0.4rem; background: var(--ra-yellow); color: var(--ra-ink); font-size: 0.7rem; font-weight: 700; letter-spacing: 0.03em; padding: 0.1rem 0.45rem; border-radius: 2px; text-transform: uppercase; }
  .refcode { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; font-size: 0.88em; }

  /* Panels */
  .panel { border-top: 1px solid var(--ra-line); padding: 1rem 0 0.25rem; margin-top: 0.25rem; }
  .panel-head { display: flex; align-items: baseline; justify-content: space-between; gap: 1rem; flex-wrap: wrap; }
  h2 { margin: 0 0 0.75rem; font-size: 1.05rem; font-weight: 700; }
  .count { color: var(--ra-muted); font-weight: 400; }
  .muted { color: var(--ra-muted); }
  .small { font-size: 0.78rem; }

  .meta { display: grid; grid-template-columns: minmax(130px, max-content) 1fr; margin: 0 0 0.75rem; font-size: 0.92rem; }
  .meta dt, .meta dd { padding: 0.5rem 0.75rem; margin: 0; border-bottom: 1px solid #ecebe6; }
  .meta dt { font-weight: 600; background: var(--ra-soft); }
  .meta dd { overflow-wrap: anywhere; }
  .note { white-space: pre-line; }
  .note.clamped { display: -webkit-box; -webkit-line-clamp: 5; line-clamp: 5; -webkit-box-orient: vertical; overflow: hidden; }

  /* Thumbnails */
  .thumbs { list-style: none; padding: 0 0 0.4rem; margin: 0 0 0.75rem; display: grid; grid-auto-flow: column; grid-auto-columns: 104px; gap: 0.6rem; overflow-x: auto; }
  .thumbs a { display: flex; flex-direction: column; gap: 0.25rem; text-decoration: none; color: var(--ra-muted); font-size: 0.72rem; }
  .thumbs img { width: 100%; aspect-ratio: 3 / 4; object-fit: cover; background: var(--ra-soft); border: 1px solid var(--ra-line); }
  .thumbs a:hover img { outline: 2px solid var(--ra-ink); outline-offset: 1px; }

  /* Contents table */
  .contents { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
  .contents th { text-align: left; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--ra-muted); font-weight: 600; padding: 0.4rem 0.6rem; border-bottom: 2px solid var(--ra-ink); }
  .contents td { padding: 0.45rem 0.6rem; border-bottom: 1px solid #ecebe6; vertical-align: top; }
  .contents tbody tr { cursor: pointer; }
  .contents tbody tr:hover { background: var(--ra-soft); }
  .row-note { color: var(--ra-muted); font-size: 0.8rem; margin-top: 0.1rem; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .nowrap { white-space: nowrap; }
  .badge-col { width: 1%; white-space: nowrap; text-align: right; }
  .badge-col .badge { margin-left: 0; }
  .sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }

  .pager { display: flex; align-items: center; justify-content: center; gap: 1rem; padding: 0.75rem 0; font-size: 0.85rem; color: var(--ra-muted); }
  .pager button { font: inherit; background: #fff; border: 1px solid var(--ra-ink); color: var(--ra-ink); padding: 0.3rem 0.8rem; border-radius: 3px; cursor: pointer; }
  .pager button:disabled { border-color: var(--ra-line); color: #b0b0ab; cursor: default; }

  /* Links */
  .links { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 0.75rem; border-top: 1px solid var(--ra-line); margin-top: 0.75rem; padding-top: 1rem; }
  .button { display: inline-block; font-size: 0.85rem; font-weight: 600; text-decoration: none; color: var(--ra-ink); border: 1px solid var(--ra-ink); padding: 0.35rem 0.85rem; border-radius: 3px; }
  .button:hover { background: var(--ra-soft); }
  .button.primary { background: var(--ra-ink); color: #fff; }
  .button.primary:hover { background: #3a3a37; }
  .formats { font-size: 0.8rem; color: var(--ra-muted); display: flex; gap: 0.6rem; }
  .formats a { color: var(--ra-link); }

  /* Footer */
  .site-footer { background: var(--ra-dark); color: #fff; border-top: 4px solid var(--ra-yellow); font-size: 0.85rem; }
  .footer-grid { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 1.5rem; padding: 1.5rem; }
  .site-footer .logo :global(svg) { height: 36px; width: auto; }
  .footer-col p { margin: 0.6rem 0 0; color: #e4e4e0; }
  .footer-col h3 { margin: 0 0 0.25rem; font-size: 0.9rem; font-weight: 700; color: #fff; }
  .footer-col ul { list-style: none; padding: 0; margin: 0.5rem 0 0; display: grid; gap: 0.3rem; }
  .site-footer a { color: #fff; }
  .footer-col ul a { text-decoration: none; }
  .footer-col ul a:hover { text-decoration: underline; }
  .footer-bottom { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem; padding: 0.75rem 1.5rem; border-top: 1px solid #3a3a37; color: #b9b9b4; font-size: 0.75rem; }
  .footer-bottom a { color: #e4e4e0; }

  @media (max-width: 640px) {
    .site-header, main, .footer-grid, .footer-bottom { padding-left: 1rem; padding-right: 1rem; }
    .header-nav { display: none; }
    .footer-grid { grid-template-columns: 1fr; }
    .meta { grid-template-columns: 1fr; }
    .meta dt { border-bottom: none; padding-bottom: 0.15rem; }
    h1 { font-size: 1.4rem; }
  }
</style>
