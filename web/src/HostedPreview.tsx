/// <reference types="vite/client" />
import screenshot from "../../docs/screenshots/workbench.png";

export default function HostedPreview() {
  return (
    <main style={{ maxWidth: 960, margin: "3rem auto", padding: "0 1.5rem" }}>
      <p style={{ opacity: 0.75 }}>Metricon · Read-only hosted preview</p>
      <h1>Local learning analytics, inspectable evidence.</h1>
      <p>This hosted preview shows the documented workbench, not a live laboratory.
        The full application runs on your own computer; no learning records are
        uploaded, processed or stored by this preview.</p>
      <a href="https://github.com/Aneesh495/metricon">Source and installation instructions</a>
      <h2>Run the actual laboratory locally</h2>
      <pre>{'make bootstrap\n.venv/bin/metricon serve --port 8000'}</pre>
      <figure style={{ margin: "2rem 0" }}>
        <img src={screenshot} alt="Metricon local workbench showing aggregate learning evidence"
          style={{ maxWidth: "100%", height: "auto", borderRadius: 8 }} />
        <figcaption>Recorded aggregate dataset view from the local application. Not live data.</figcaption>
      </figure>
      <p>The local service supports immutable imports, model and calibration diagnostics,
        controlled experiments and inspectable planning. The hosted preview deliberately has no import
        form, API service or shared database.</p>
    </main>
  );
}
