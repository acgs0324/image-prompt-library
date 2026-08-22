import { useState, type FormEvent } from 'react';
import { Images, X } from 'lucide-react';
import { useModalFocus } from '../hooks/useModalFocus';
import type { Translator } from '../utils/i18n';

export default function PasteImageCountModal({
  t,
  onCancel,
  onConfirm,
}: {
  t: Translator;
  onCancel: () => void;
  onConfirm: (count: number) => void;
}) {
  const [count, setCount] = useState('1');
  const [error, setError] = useState(false);
  const { containerRef, handleModalKeyDown } = useModalFocus<HTMLDivElement>(onCancel, {
    fallbackFocusSelector: '.toolbar-search input',
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const parsedCount = Number(count.trim());
    if (!Number.isInteger(parsedCount) || parsedCount < 1 || parsedCount > 100) {
      setError(true);
      return;
    }
    onConfirm(parsedCount);
  };

  return (
    <div className="modal-backdrop paste-count-backdrop" onClick={onCancel}>
      <div
        ref={containerRef}
        className="modal polished-modal paste-count-modal"
        onClick={event => event.stopPropagation()}
        onKeyDown={handleModalKeyDown}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="paste-count-title"
        aria-describedby="paste-count-help"
      >
        <button type="button" className="close" onClick={onCancel} aria-label={t('close')}>
          <X size={20} strokeWidth={2.25} />
        </button>
        <div className="paste-count-icon" aria-hidden="true"><Images size={22} /></div>
        <div className="paste-count-copy">
          <p className="modal-kicker">{t('newReference')}</p>
          <h2 id="paste-count-title">{t('pasteImageCountTitle')}</h2>
          <p id="paste-count-help">{t('pasteImageCountPrompt')}</p>
        </div>
        <form onSubmit={submit} noValidate>
          <label className="field paste-count-field">
            <span>{t('pasteImageCountLabel')}</span>
            <input
              data-modal-initial-focus
              type="number"
              inputMode="numeric"
              min="1"
              max="100"
              step="1"
              value={count}
              onChange={event => { setCount(event.target.value); setError(false); }}
              aria-invalid={error}
              aria-describedby={error ? 'paste-count-error' : undefined}
            />
          </label>
          {error && <p id="paste-count-error" className="paste-count-error" role="alert">{t('pasteImageCountInvalid')}</p>}
          <div className="paste-count-actions">
            <button type="button" className="secondary" onClick={onCancel}>{t('cancel')}</button>
            <button type="submit" className="primary">{t('continue')}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
