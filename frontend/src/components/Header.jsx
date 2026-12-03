/** Cabeçalho do app: marca, descrição curta, botão de provedor/modelo (abre chaves da sessão) e navegação. */
export default function Header({ llm, hasSessionKeys, onOpenKeys, nav }) {
  return (
    <header className="app-header">
      <div className="container app-header-inner">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M4 13v-1a8 8 0 0 1 16 0v1" />
              <rect x="2.5" y="12.5" width="3.5" height="5.5" rx="1.5" />
              <rect x="18" y="12.5" width="3.5" height="5.5" rx="1.5" />
              <path d="M19.5 18v.5A2.5 2.5 0 0 1 17 21h-3.5" />
              <path d="M12 8.4l.85 2.15 2.15.85-2.15.85L12 14.4l-.85-2.15L9 11.4l2.15-.85L12 8.4z" fill="currentColor" stroke="none" />
            </svg>
          </span>
          <div>
            <h1>FellowSupport</h1>
            <p className="hint">Suporte técnico adaptado ao perfil de cada cliente</p>
          </div>
        </div>
        {llm && (
          <button
            type="button"
            className="header-llm-btn"
            onClick={onOpenKeys}
            aria-label="Configurar chaves da sessão (provedor e modelo)"
          >
            <span className="header-llm">
              <span>Provedor: {llm.provider}</span>
              {llm.model && <span className="header-llm-model">Modelo: {llm.model}</span>}
              <span className="header-llm-keys">
                {hasSessionKeys ? "Chaves: sessão ativa" : "Configurar chaves"}
              </span>
            </span>
          </button>
        )}
      </div>
      {nav && <nav className="container app-nav" aria-label="Seções">{nav}</nav>}
    </header>
  );
}
