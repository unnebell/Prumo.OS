(function () {
  // Modais personalizados para substituir alert() e confirm() nativos
  const PrumoModal = (() => {
    const backdrop = document.getElementById('prumo-modal-backdrop');
    const titleEl = document.getElementById('prumo-modal-title');
    const messageEl = document.getElementById('prumo-modal-message');
    const closeBtn = document.getElementById('prumo-modal-close');
    const cancelBtn = document.getElementById('prumo-modal-cancel');
    const confirmBtn = document.getElementById('prumo-modal-confirm');

    let activeResolver = null;

    function close(result) {
      if (!backdrop) return;
      backdrop.hidden = true;
      backdrop.setAttribute('aria-hidden', 'true');
      const resolver = activeResolver;
      activeResolver = null;
      if (resolver) resolver(result);
    }

    function open({ title, message, confirmLabel, cancelLabel, isAlert, isDanger }) {
      if (!backdrop || !titleEl || !messageEl || !confirmBtn || !cancelBtn) {
        return Promise.resolve(isAlert ? true : window.confirm(message));
      }
      if (activeResolver) close(false);

      titleEl.textContent = title || (isAlert ? 'Aviso' : 'Confirmar ação');
      messageEl.textContent = message || '';
      confirmBtn.textContent = confirmLabel || (isAlert ? 'OK' : 'Confirmar');
      confirmBtn.className = isDanger ? 'btn btn-danger' : 'btn btn-primary';
      cancelBtn.textContent = cancelLabel || 'Cancelar';
      cancelBtn.style.display = isAlert ? 'none' : '';

      backdrop.hidden = false;
      backdrop.setAttribute('aria-hidden', 'false');
      setTimeout(() => confirmBtn.focus(), 10);

      return new Promise((resolve) => {
        activeResolver = resolve;
      });
    }

    if (backdrop) {
      closeBtn?.addEventListener('click', () => close(false));
      cancelBtn?.addEventListener('click', () => close(false));
      confirmBtn?.addEventListener('click', () => close(true));
      backdrop.addEventListener('click', (e) => {
        if (e.target === backdrop) close(false);
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !backdrop.hidden) {
          close(false);
        }
      });
    }

    return {
      confirm: (opts) => open({ ...opts, isAlert: false }),
      alert: (message, title = 'Aviso') => open({ title, message, confirmLabel: 'OK', isAlert: true }),
    };
  })();

  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (!(form instanceof HTMLFormElement)) return;
    const confirmMsg = form.dataset.confirm;
    if (!confirmMsg || form.dataset.confirmBypass === '1') return;

    e.preventDefault();
    const accepted = await PrumoModal.confirm({
      title: form.dataset.confirmTitle || 'Confirmar ação',
      message: confirmMsg,
      confirmLabel: form.dataset.confirmBtn || 'Confirmar',
      cancelLabel: 'Cancelar',
      isDanger: form.dataset.confirmDanger !== '0',
    });
    if (accepted) {
      form.dataset.confirmBypass = '1';
      form.submit();
    }
  });

  // Preview em tempo real na tela de configurações de tema
  const themeForm = document.getElementById('company-settings-form');
  if (themeForm) {
    const updatePreviewTheme = (e) => {
      const modeSelect = themeForm.querySelector('[name="theme_mode"]');
      if (e && e.target && e.target.matches('input[type="color"]') && modeSelect) {
        modeSelect.value = 'custom';
      }
      const mode = modeSelect?.value || 'light';
      document.documentElement.setAttribute('data-theme', mode);
      const customBg = themeForm.querySelector('[name="background_color"]')?.value;
      const customText = themeForm.querySelector('[name="text_color"]')?.value;
      const customPrimary = themeForm.querySelector('[name="primary_color"]')?.value;
      const customSecondary = themeForm.querySelector('[name="secondary_color"]')?.value;
      if (mode === 'custom') {
        document.documentElement.style.setProperty('--custom-bg', customBg);
        document.documentElement.style.setProperty('--custom-text', customText);
        document.documentElement.style.setProperty('--custom-primary', customPrimary);
        document.documentElement.style.setProperty('--custom-secondary', customSecondary);
      }
    };
    themeForm.addEventListener('input', updatePreviewTheme);
    themeForm.addEventListener('change', updatePreviewTheme);
  }

  // Gerenciador dinâmico de múltiplas tabelas e itens da Proposta + cálculo de m² e totais
  const tablesContainer = document.getElementById('proposal-tables-container');
  const addTableBtn = document.getElementById('add-proposal-table-btn');

  function parseBrNumber(raw) {
    if (!raw) return 0;
    const str = String(raw).trim().replace(/\s/g, '');
    if (!str) return 0;
    const normalized = str.includes(',')
      ? str.replace(/\./g, '').replace(',', '.')
      : /^\d{1,3}(\.\d{3})+$/.test(str)
        ? str.replace(/\./g, '')
        : str;
    const val = parseFloat(normalized);
    return Number.isFinite(val) ? Math.max(0, val) : 0;
  }

  function formatBr(val) {
    return Math.max(0, val).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  const integerOnlySelector =
    '[data-integer-only], [name="entry_percent"], [name="cash_discount_percent"], [name="default_entry_percent"], [name="default_cash_discount_percent"]';

  // Impede valores negativos em todos os campos numéricos e decimais nos campos inteiros
  document.addEventListener('keydown', function (e) {
    if (
      e.target.matches(integerOnlySelector) &&
      (e.key === '.' || e.key === ',' || e.key === 'e' || e.key === 'E' || e.key === '+' || e.key === 'Decimal')
    ) {
      e.preventDefault();
      return;
    }
    if (
      (e.target.matches('input[type="number"]') ||
        e.target.matches('[name="item_width[]"], [name="item_height[]"], [name="item_price[]"], [name="item_price_m2[]"], [name="custom_cash_value"]')) &&
      (e.key === '-' || e.key === 'Subtract')
    ) {
      e.preventDefault();
    }
  });

  // Formatação automática de milhar (padrão brasileiro: 1.250,00)
  function formatThousandsString(rawVal, decimalsOnBlur) {
    let str = String(rawVal || '').trim().replace(/\s/g, '').replace(/-/g, '');
    if (!str) return '';
    // Mantém apenas dígitos, pontos e vírgulas
    str = str.replace(/[^0-9.,]/g, '');
    if (!str) return '';

    let intPart = '';
    let decPart = null;
    if (str.includes(',')) {
      const idx = str.indexOf(',');
      intPart = str.slice(0, idx).replace(/\./g, '');
      decPart = str.slice(idx + 1).replace(/[.,]/g, '');
    } else {
      intPart = str.replace(/\./g, '');
    }

    intPart = intPart.replace(/^0+(?=\d)/, '') || '0';
    const intFormatted = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, '.');

    if (decimalsOnBlur !== null && decimalsOnBlur !== undefined) {
      const decNorm = (decPart || '').padEnd(decimalsOnBlur, '0').slice(0, decimalsOnBlur);
      return decimalsOnBlur > 0 ? `${intFormatted},${decNorm}` : intFormatted;
    }
    return decPart !== null ? `${intFormatted},${decPart}` : intFormatted;
  }

  function getThousandsDecimals(el) {
    if (el.dataset.thousands) return parseInt(el.dataset.thousands, 10);
    if (el.matches('[name="item_width[]"], [name="item_height[]"]')) return 3;
    if (el.matches('[name="item_price[]"], [name="item_price_m2[]"], [name="custom_cash_value"]')) return 2;
    return null;
  }

  const thousandsSelector =
    '[data-thousands], [name="item_width[]"], [name="item_height[]"], [name="item_price[]"], [name="item_price_m2[]"], [name="custom_cash_value"]';

  document.addEventListener('input', function (e) {
    if (e.target.matches(integerOnlySelector)) {
      const raw = e.target.value;
      if (raw === '') return;
      let digits = raw.replace(/\D/g, '');
      if (digits === '') {
        e.target.value = '';
        return;
      }
      digits = digits.replace(/^0+(?=\d)/, '');
      const minVal = e.target.min !== '' ? parseInt(e.target.min, 10) : 0;
      const maxVal = e.target.max !== '' ? parseInt(e.target.max, 10) : null;
      let num = parseInt(digits, 10);
      if (num < minVal) num = minVal;
      if (maxVal !== null && num > maxVal) num = maxVal;
      const nextVal = String(num);
      if (e.target.value !== nextVal) {
        e.target.value = nextVal;
      }
      return;
    }
    if (e.target.matches('input[type="number"]')) {
      const raw = e.target.value;
      if (raw === '') return;
      const minVal = e.target.min !== '' ? parseFloat(e.target.min) : 0;
      const maxVal = e.target.max !== '' ? parseFloat(e.target.max) : null;
      let num = parseFloat(raw);
      if (Number.isFinite(num)) {
        if (num < minVal) e.target.value = String(minVal);
        if (maxVal !== null && num > maxVal) e.target.value = String(maxVal);
      }
    }
    if (e.target.matches(thousandsSelector)) {
      const oldVal = e.target.value;
      const formatted = formatThousandsString(oldVal, null);
      if (oldVal !== formatted) {
        e.target.value = formatted;
      }
    }
  }, true);

  document.addEventListener('blur', function (e) {
    if (e.target.matches && e.target.matches(thousandsSelector)) {
      const raw = e.target.value.trim();
      if (raw) {
        const decimals = getThousandsDecimals(e.target);
        e.target.value = formatThousandsString(raw, decimals);
      }
      recalculateProposal(e.target);
    }
  }, true);

  // Cálculo em tempo real das datas previstas em dias úteis (Material, Instalação e Validade)
  function addBusinessDaysJs(startDate, businessDays) {
    const result = new Date(startDate.getFullYear(), startDate.getMonth(), startDate.getDate());
    let left = Math.max(0, parseInt(businessDays || '0', 10) || 0);
    while (left > 0) {
      result.setDate(result.getDate() + 1);
      const day = result.getDay();
      if (day !== 0 && day !== 6) {
        left -= 1;
      }
    }
    return result;
  }

  function formatDateBrJs(dateObj) {
    return dateObj.toLocaleDateString('pt-BR');
  }

  function updateDeadlinePreviews() {
    const valPreview = document.getElementById('validity-date-preview');
    const matPreview = document.getElementById('material-date-preview');
    const instPreview = document.getElementById('installation-date-preview');
    if (!valPreview && !matPreview && !instPreview) return;

    const paymentForm = document.getElementById('proposal-payment-form');
    const issueVal =
      document.querySelector('[name="issue_date"]')?.value || paymentForm?.dataset.issueDate;
    const valDays = Math.max(0, parseInt(document.querySelector('[name="validity_days"]')?.value || '0', 10) || 0);
    const matDays = Math.max(0, parseInt(document.querySelector('[name="material_deadline_days"]')?.value || '0', 10) || 0);
    const instDays = Math.max(0, parseInt(document.querySelector('[name="installation_deadline_days"]')?.value || '0', 10) || 0);

    let baseDate = new Date();
    if (issueVal && /^\d{4}-\d{2}-\d{2}$/.test(issueVal)) {
      const [y, m, d] = issueVal.split('-').map(Number);
      baseDate = new Date(y, m - 1, d);
    }

    const valDate = new Date(baseDate.getFullYear(), baseDate.getMonth(), baseDate.getDate() + valDays);
    const matDate = addBusinessDaysJs(baseDate, matDays);
    const instDate = addBusinessDaysJs(matDate, instDays);

    if (valPreview) {
      valPreview.textContent = `Válida até: ${formatDateBrJs(valDate)} (${valDays} dias)`;
    }
    if (matPreview) {
      matPreview.textContent = `${matDays} dias úteis após o aceite.`;
    }
    if (instPreview) {
      instPreview.textContent = `${instDays} dias úteis após recebimento de material, de acordo com o cronograma da obra e vãos prontos.`;
    }
  }

  document.querySelector('[name="issue_date"]')?.addEventListener('input', updateDeadlinePreviews);
  document.querySelector('[name="validity_days"]')?.addEventListener('input', updateDeadlinePreviews);
  document.querySelector('[name="material_deadline_days"]')?.addEventListener('input', updateDeadlinePreviews);
  document.querySelector('[name="installation_deadline_days"]')?.addEventListener('input', updateDeadlinePreviews);
  updateDeadlinePreviews();

  // Modalidade da Introdução (fornecimento e instalação / somente fornecimento / somente instalação)
  const introTextarea = document.querySelector('[name="intro_text"]');
  const modalityBtns = document.querySelectorAll('.intro-modality-chip');
  if (introTextarea && modalityBtns.length > 0) {
    const modalityRegex = /(fornecimento\s+e\s+instala[cç][aã]o|somente\s+fornecimento|somente\s+instala[cç][aã]o|\{\{\s*modalidade_servico\s*\}\})/i;
    const defaultIntroBase =
      'Atendendo à vossa solicitação, segue nossa proposta técnica e comercial para {MOD} de esquadrias de acordo com os projetos e planilhas anexo a esta proposta, assim como estabelece as Normas da ABNT – Associação Brasileira de Normas Técnica.';

    const syncModalityButtons = (forcedModality) => {
      const text = (introTextarea.value || '').toLowerCase();
      let selectedValue = forcedModality ? forcedModality.toLowerCase() : null;
      if (!selectedValue) {
        const match = text.match(/(somente\s+fornecimento|somente\s+instala[cç][aã]o|fornecimento\s+e\s+instala[cç][aã]o)/i);
        selectedValue = match ? match[1].toLowerCase() : null;
      }

      modalityBtns.forEach((btn) => {
        const mod = (btn.dataset.introModality || '').toLowerCase();
        const isActive = Boolean(selectedValue && mod === selectedValue);
        btn.classList.toggle('active', isActive);
        btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      });
    };

    syncModalityButtons();
    introTextarea.addEventListener('input', () => syncModalityButtons());

    modalityBtns.forEach((btn) => {
      btn.addEventListener('click', function () {
        const chosen = btn.dataset.introModality;
        const current = introTextarea.value || '';
        if (!current.trim()) {
          introTextarea.value = defaultIntroBase.replace('{MOD}', chosen);
        } else if (modalityRegex.test(current)) {
          introTextarea.value = current.replace(modalityRegex, chosen);
        } else {
          introTextarea.value = `${current.trim()}\n\nModalidade: ${chosen}.`;
        }
        syncModalityButtons(chosen);
      });
    });
  }

  // Gerenciamento dinâmico de múltiplos destinatários/clientes + autocompletar do datalist
  const recipientsList = document.getElementById('proposal-recipients-list');
  const addRecipientBtn = document.getElementById('add-recipient-btn');
  const hiddenClientNameInput = document.querySelector('[name="client_name"]');
  const clientDatalist = document.getElementById('clients-datalist');
  const builderDatalist = document.getElementById('builders-datalist');
  const enterpriseDatalist = document.getElementById('enterprises-datalist');

  const builderNameInput = document.querySelector('[name="responsible_company_name"]');
  const builderCnpjInput = document.querySelector('[name="responsible_company_cnpj"]');
  const obraInput = document.querySelector('[name="client_building"]');

  if (builderNameInput && builderDatalist) {
    const syncBuilderFromDatalist = () => {
      const val = builderNameInput.value.trim().toLowerCase();
      if (!val) return;
      const match = Array.from(builderDatalist.options).find(
        (opt) => (opt.value || '').trim().toLowerCase() === val
      );
      if (match && builderCnpjInput && !builderCnpjInput.value.trim() && match.dataset.cnpj) {
        builderCnpjInput.value = match.dataset.cnpj;
      }
    };
    builderNameInput.addEventListener('change', syncBuilderFromDatalist);
    builderNameInput.addEventListener('input', syncBuilderFromDatalist);
  }

  if (obraInput && enterpriseDatalist) {
    const syncEnterpriseFromDatalist = () => {
      const val = obraInput.value.trim().toLowerCase();
      if (!val) return;
      const match = Array.from(enterpriseDatalist.options).find(
        (opt) => (opt.value || '').trim().toLowerCase() === val
      );
      if (!match) return;
      const setIfEmpty = (fieldName, dataVal) => {
        const el = document.querySelector(`[name="${fieldName}"]`);
        if (el && !el.value.trim() && dataVal) {
          el.value = dataVal;
        }
      };
      setIfEmpty('responsible_company_name', match.dataset.builder);
      setIfEmpty('responsible_company_cnpj', match.dataset.cnpj);
      setIfEmpty('client_address', match.dataset.address);
      setIfEmpty('client_neighborhood', match.dataset.neighborhood);
      setIfEmpty('client_city', match.dataset.city);
      setIfEmpty('client_state', match.dataset.state);
    };
    obraInput.addEventListener('change', syncEnterpriseFromDatalist);
    obraInput.addEventListener('input', syncEnterpriseFromDatalist);
  }

  const syncHiddenClientName = () => {
    if (!recipientsList || !hiddenClientNameInput) return;
    const names = Array.from(recipientsList.querySelectorAll('[name="recipient_name[]"]'))
      .map((inp) => inp.value.trim())
      .filter(Boolean);
    hiddenClientNameInput.value = names[0] || '';
  };

  if (recipientsList) {
    const buildRecipientRow = () => {
      const row = document.createElement('div');
      row.className = 'recipient-row';
      row.innerHTML = `
        <div class="form-group recipient-col-prefix">
          <label>Prefixo</label>
          <input type="text" name="recipient_prefix[]" list="recipient-prefix-datalist" value="At." placeholder="At." autocomplete="off">
        </div>
        <div class="form-group recipient-col-name">
          <label>Nome / Destinatário <span class="req-star">*</span></label>
          <input type="text" name="recipient_name[]" list="clients-datalist" placeholder="Nome do cliente, arquiteto ou empresa" autocomplete="off">
        </div>
        <div class="form-group recipient-col-contact">
          <label>Telefone (opcional)</label>
          <div class="recipient-contact-field">
            <span class="recipient-contact-badge">TEL.:</span>
            <input type="text" name="recipient_phone[]" placeholder="Opcional" autocomplete="off">
          </div>
        </div>
        <div class="form-group recipient-col-contact">
          <label>E-mail (opcional)</label>
          <div class="recipient-contact-field">
            <span class="recipient-contact-badge">E-MAIL:</span>
            <input type="text" name="recipient_email[]" placeholder="Opcional" autocomplete="off">
          </div>
        </div>
        <div class="recipient-col-remove">
          <button type="button" class="btn-icon-remove remove-recipient-btn" title="Remover destinatário">×</button>
        </div>
      `;
      return row;
    };

    const autocompleteRowFromDatalist = (nameInput) => {
      if (!clientDatalist) return;
      const val = nameInput.value.trim().toLowerCase();
      if (!val) return;
      const match = Array.from(clientDatalist.options).find(
        (opt) => (opt.value || '').trim().toLowerCase() === val
      );
      if (!match) return;

      const row = nameInput.closest('.recipient-row');
      if (row) {
        const phoneInput = row.querySelector('[name="recipient_phone[]"]');
        const emailInput = row.querySelector('[name="recipient_email[]"]');
        if (phoneInput && !phoneInput.value.trim() && match.dataset.phone) {
          phoneInput.value = match.dataset.phone;
        }
        if (emailInput && !emailInput.value.trim() && match.dataset.email) {
          emailInput.value = match.dataset.email;
        }
      }

      const allRows = Array.from(recipientsList.querySelectorAll('.recipient-row'));
      if (row && allRows.indexOf(row) === 0) {
        const setIfEmpty = (fieldName, dataVal) => {
          const el = document.querySelector(`[name="${fieldName}"]`);
          if (el && !el.value.trim() && dataVal) {
            el.value = dataVal;
          }
        };
        setIfEmpty('client_building', match.dataset.building);
        setIfEmpty('client_address', match.dataset.address);
        setIfEmpty('client_neighborhood', match.dataset.neighborhood);
        setIfEmpty('client_city', match.dataset.city);
        setIfEmpty('client_state', match.dataset.state);
      }
    };

    if (addRecipientBtn) {
      addRecipientBtn.addEventListener('click', function () {
        const newRow = buildRecipientRow();
        recipientsList.appendChild(newRow);
        newRow.querySelector('[name="recipient_name[]"]')?.focus();
        syncHiddenClientName();
      });
    }

    const recipientsAlert = document.getElementById('recipients-validation-alert');

    const clearRecipientValidation = () => {
      recipientsList.querySelectorAll('.input-invalid').forEach((el) => el.classList.remove('input-invalid'));
      if (recipientsAlert) {
        recipientsAlert.textContent = '';
        recipientsAlert.hidden = true;
      }
    };

    recipientsList.addEventListener('click', function (e) {
      const removeBtn = e.target.closest('.remove-recipient-btn');
      if (!removeBtn) return;
      const rows = recipientsList.querySelectorAll('.recipient-row');
      const row = removeBtn.closest('.recipient-row');
      if (!row) return;
      if (rows.length > 1) {
        row.remove();
      } else {
        const prefixEl = row.querySelector('[name="recipient_prefix[]"]');
        if (prefixEl) prefixEl.value = 'At.';
        const nameEl = row.querySelector('[name="recipient_name[]"]');
        if (nameEl) nameEl.value = '';
        const phoneEl = row.querySelector('[name="recipient_phone[]"]');
        if (phoneEl) phoneEl.value = '';
        const emailEl = row.querySelector('[name="recipient_email[]"]');
        if (emailEl) emailEl.value = '';
      }
      clearRecipientValidation();
      syncHiddenClientName();
    });

    recipientsList.addEventListener('input', function (e) {
      if (e.target.matches('[name="recipient_name[]"]')) {
        if (e.target.value.trim()) {
          e.target.classList.remove('input-invalid');
        }
        const stillEmpty = Array.from(recipientsList.querySelectorAll('[name="recipient_name[]"]')).some(
          (inp) => !inp.value.trim()
        );
        if (!stillEmpty && recipientsAlert) {
          recipientsAlert.textContent = '';
          recipientsAlert.hidden = true;
        }
        syncHiddenClientName();
      }
    });

    recipientsList.addEventListener('change', function (e) {
      if (e.target.matches('[name="recipient_name[]"]')) {
        autocompleteRowFromDatalist(e.target);
        syncHiddenClientName();
      }
    });

    const parentForm = recipientsList.closest('form');
    if (parentForm) {
      parentForm.addEventListener('submit', function (e) {
        syncHiddenClientName();
        const nameInputs = Array.from(recipientsList.querySelectorAll('[name="recipient_name[]"]'));
        const firstEmpty = nameInputs.find((inp) => !inp.value.trim());
        if (firstEmpty) {
          e.preventDefault();
          clearRecipientValidation();
          nameInputs.forEach((inp) => {
            if (!inp.value.trim()) inp.classList.add('input-invalid');
          });
          if (recipientsAlert) {
            recipientsAlert.textContent =
              'Falta preencher campos obrigatórios: informe o nome do solicitante ou remova a linha em branco.';
            recipientsAlert.hidden = false;
          }
          firstEmpty.scrollIntoView({ behavior: 'smooth', block: 'center' });
          firstEmpty.focus();
        }
      });
    }
    syncHiddenClientName();
  } else if (hiddenClientNameInput && clientDatalist) {
    hiddenClientNameInput.addEventListener('change', function () {
      const val = hiddenClientNameInput.value.trim().toLowerCase();
      if (!val) return;
      const match = Array.from(clientDatalist.options).find(
        (opt) => (opt.value || '').trim().toLowerCase() === val
      );
      if (!match) return;
      const setIfEmpty = (fieldName, dataVal) => {
        const el = document.querySelector(`[name="${fieldName}"]`);
        if (el && !el.value.trim() && dataVal) {
          el.value = dataVal;
        }
      };
      setIfEmpty('client_building', match.dataset.building);
      setIfEmpty('client_address', match.dataset.address);
      setIfEmpty('client_neighborhood', match.dataset.neighborhood);
      setIfEmpty('client_city', match.dataset.city);
      setIfEmpty('client_state', match.dataset.state);
    });
  }

  // Pré-definições de Normas ABNT por tópico do projeto (sem duplicar normas e sem auto-selecionar outros tópicos)
  const normsTextarea = document.querySelector('[name="regulatory_norms"]');
  const normPresetBtns = document.querySelectorAll('[data-norm-preset]');
  if (normsTextarea && normPresetBtns.length > 0) {
    const splitLines = (txt) =>
      (txt || '')
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean);

    const getNormKey = (line) => {
      const m = (line || '').match(/ABNT\s+NBR\s+(\d+)/i);
      if (m) return `NBR_${m[1]}`;
      return (line || '').toLowerCase().replace(/^[-•\s]+/, '');
    };

    const dedupeLines = (lines) => {
      const seen = new Set();
      const result = [];
      lines.forEach((line) => {
        const k = getNormKey(line);
        if (!seen.has(k)) {
          seen.add(k);
          result.push(line);
        }
      });
      return result;
    };

    const selectedSlugs = new Set();

    const renderNormChipStates = () => {
      let activeCount = 0;
      normPresetBtns.forEach((btn) => {
        const isActive = selectedSlugs.has(btn.dataset.normPreset);
        btn.classList.toggle('active', isActive);
        btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
        if (isActive) activeCount += 1;
      });
      const normsCounter = document.querySelector('[data-norms-count]');
      if (normsCounter) {
        normsCounter.textContent = `${activeCount} selecionado${activeCount === 1 ? '' : 's'}`;
      }
    };

    // Garante deduplicação inicial caso haja normas repetidas no texto salvo
    const initialLines = splitLines(normsTextarea.value);
    const dedupedInitial = dedupeLines(initialLines);
    if (dedupedInitial.length !== initialLines.length) {
      normsTextarea.value = dedupedInitial.join('\n');
    }

    // Na carga inicial, identifica apenas o conjunto mínimo de tópicos que cobre as normas já presentes
    const initialKeys = new Set(dedupedInitial.map(getNormKey));
    const coveredKeys = new Set();
    const btnsBySizeDesc = Array.from(normPresetBtns).sort(
      (a, b) => splitLines(b.dataset.norms).length - splitLines(a.dataset.norms).length
    );
    btnsBySizeDesc.forEach((btn) => {
      const presetKeys = splitLines(btn.dataset.norms).map(getNormKey);
      const allPresent = presetKeys.length > 0 && presetKeys.every((k) => initialKeys.has(k));
      const addsNew = presetKeys.some((k) => !coveredKeys.has(k));
      if (allPresent && addsNew) {
        selectedSlugs.add(btn.dataset.normPreset);
        presetKeys.forEach((k) => coveredKeys.add(k));
      }
    });
    renderNormChipStates();

    normsTextarea.addEventListener('input', function () {
      const currentKeys = new Set(splitLines(normsTextarea.value).map(getNormKey));
      let changed = false;
      normPresetBtns.forEach((btn) => {
        const slug = btn.dataset.normPreset;
        if (!selectedSlugs.has(slug)) return;
        const presetKeys = splitLines(btn.dataset.norms).map(getNormKey);
        if (presetKeys.length === 0 || !presetKeys.every((k) => currentKeys.has(k))) {
          selectedSlugs.delete(slug);
          changed = true;
        }
      });
      if (changed) {
        renderNormChipStates();
      }
    });

    normPresetBtns.forEach((btn) => {
      btn.addEventListener('click', function () {
        const slug = btn.dataset.normPreset;
        const presetLines = splitLines(btn.dataset.norms);
        let currentLines = dedupeLines(splitLines(normsTextarea.value));

        if (selectedSlugs.has(slug)) {
          selectedSlugs.delete(slug);
          const keepOtherActive = new Set();
          normPresetBtns.forEach((other) => {
            if (selectedSlugs.has(other.dataset.normPreset)) {
              splitLines(other.dataset.norms).forEach((l) => keepOtherActive.add(getNormKey(l)));
            }
          });
          const keysToRemove = new Set(presetLines.map(getNormKey));
          currentLines = currentLines.filter((l) => {
            const k = getNormKey(l);
            return !keysToRemove.has(k) || keepOtherActive.has(k);
          });
        } else {
          selectedSlugs.add(slug);
          const existingKeys = new Set(currentLines.map(getNormKey));
          presetLines.forEach((l) => {
            const k = getNormKey(l);
            if (!existingKeys.has(k)) {
              currentLines.push(l);
              existingKeys.add(k);
            }
          });
        }

        normsTextarea.value = currentLines.join('\n');
        renderNormChipStates();
      });
    });
  }

  // Construtor guiado de Composição / Especificações Técnicas (painel minimalista em 3 abas + filtro)
  const compTextarea = document.querySelector('[name="technical_composition"]');
  const compChips = document.querySelectorAll('.comp-chip');
  const compTabBtns = document.querySelectorAll('[data-comp-tab]');
  const compPanes = document.querySelectorAll('[data-comp-pane]');
  const lineFilterTabs = document.querySelectorAll('[data-line-filter]');

  if (compTabBtns.length > 0) {
    compTabBtns.forEach((tab) => {
      tab.addEventListener('click', function () {
        const target = tab.dataset.compTab;
        compTabBtns.forEach((t) => t.classList.toggle('active', t === tab));
        compPanes.forEach((pane) => pane.classList.toggle('active', pane.dataset.compPane === target));
      });
    });
  }

  if (lineFilterTabs.length > 0) {
    lineFilterTabs.forEach((tab) => {
      tab.addEventListener('click', function () {
        const filter = tab.dataset.lineFilter;
        lineFilterTabs.forEach((t) => t.classList.toggle('active', t === tab));
        document.querySelectorAll('[data-line-cat]').forEach((chip) => {
          const show = filter === 'all' || chip.dataset.lineCat === filter;
          chip.style.display = show ? '' : 'none';
        });
      });
    });
  }

  if (compTextarea && compChips.length > 0) {
    const updateCompCounts = () => {
      const counts = { linha: 0, acabamento: 0, acessorios: 0 };
      compChips.forEach((chip) => {
        if (!chip.classList.contains('active')) return;
        const g = chip.dataset.compGroup;
        if (g === 'hydro' || g === 'system' || g === 'box') counts.linha += 1;
        else if (g === 'finish_type' || g === 'finish_color') counts.acabamento += 1;
        else if (g === 'accessory') counts.acessorios += 1;
      });
      Object.entries(counts).forEach(([key, val]) => {
        const badge = document.querySelector(`[data-comp-count="${key}"]`);
        if (badge) badge.textContent = String(val);
      });
    };

    const syncCompChips = () => {
      const text = (compTextarea.value || '').toLowerCase();
      compChips.forEach((chip) => {
        const val = (chip.dataset.compValue || '').toLowerCase();
        const isActive = Boolean(val && text.includes(val));
        chip.classList.toggle('active', isActive);
        chip.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      });
      updateCompCounts();
    };

    const rebuildCompositionText = () => {
      const hydroSelected = [];
      const systemSelected = [];
      const boxSelected = [];
      const finishTypes = [];
      const finishColors = [];
      const accessories = [];

      compChips.forEach((chip) => {
        if (!chip.classList.contains('active')) return;
        const group = chip.dataset.compGroup;
        const val = chip.dataset.compValue;
        if (group === 'hydro') hydroSelected.push(val);
        else if (group === 'system') systemSelected.push(val);
        else if (group === 'box') boxSelected.push(val);
        else if (group === 'finish_type') finishTypes.push(val);
        else if (group === 'finish_color') finishColors.push(val);
        else if (group === 'accessory') accessories.push(val);
      });

      const line1Parts = [];
      if (hydroSelected.length > 0) {
        line1Parts.push(`Alumínio Hydro linha ${hydroSelected.join(', ')}`);
      }
      if (systemSelected.length > 0) {
        line1Parts.push(systemSelected.join(', '));
      }
      if (boxSelected.length > 0) {
        line1Parts.push(boxSelected.join(', '));
      }
      const line1 = line1Parts.length > 0 ? line1Parts.join(' / ') : 'A definir';

      const finishTypeStr = finishTypes.join(' / ');
      const finishColorStr = finishColors.join(', ');
      let line2 = 'A definir';
      if (finishTypeStr && finishColorStr) {
        line2 = `${finishTypeStr} - ${finishColorStr}`;
      } else if (finishTypeStr || finishColorStr) {
        line2 = finishTypeStr || finishColorStr;
      }

      const line3 = accessories.length > 0 ? accessories.join(', ') : 'A definir';

      compTextarea.value = [
        `1. Linha Especificada Utilizada: ${line1}.`,
        `2. Acabamento Superficial: ${line2}.`,
        `3. Acessórios Utilizados: ${line3}.`,
      ].join('\n');
      updateCompCounts();
    };

    syncCompChips();
    compTextarea.addEventListener('input', syncCompChips);

    compChips.forEach((chip) => {
      chip.addEventListener('click', function () {
        const nextState = !chip.classList.contains('active');
        chip.classList.toggle('active', nextState);
        chip.setAttribute('aria-pressed', nextState ? 'true' : 'false');
        rebuildCompositionText();
      });
    });
  }

  function roundUpPrice(val) {
    return Math.ceil(Math.round(Math.max(0, val) * 1e6) / 1e6);
  }

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function getPaymentParams() {
    const rawEntryPct =
      document.querySelector('[name="entry_percent"]')?.value ?? tablesContainer?.dataset.entryPercent;
    const entryPct = rawEntryPct !== undefined && rawEntryPct !== ''
      ? Math.max(0, Math.min(100, parseInt(rawEntryPct, 10) || 0))
      : 50;
    const rawInst =
      document.querySelector('[name="installments_count"]')?.value ?? tablesContainer?.dataset.installments;
    const installments = Math.max(1, parseInt(rawInst || '1', 10) || 1);
    const rawDiscPct =
      document.querySelector('[name="cash_discount_percent"]')?.value ?? tablesContainer?.dataset.cashDiscount;
    const discPct = rawDiscPct !== undefined && rawDiscPct !== ''
      ? Math.max(0, Math.min(100, parseInt(rawDiscPct, 10) || 0))
      : 5;
    const customCashEl = document.querySelector('[name="custom_cash_value"]');
    const customCashRaw = customCashEl ? customCashEl.value : tablesContainer?.dataset.customCash;
    return { entryPct, installments, discPct, customCashRaw };
  }

  function recalculateProposal(changedTarget) {
    if (!tablesContainer) return;
    let grandTotal = 0;
    const tableSummaries = [];

    tablesContainer.querySelectorAll('.proposal-table-card').forEach(function (card, cardIdx) {
      let tableTotal = 0;
      card.querySelectorAll('.proposal-items-body tr').forEach(function (tr, idx) {
        const orderInput = tr.querySelector('[name="item_order[]"]');
        if (orderInput && !orderInput.value) orderInput.value = idx + 1;

        const widthInput = tr.querySelector('[name="item_width[]"]');
        const heightInput = tr.querySelector('[name="item_height[]"]');
        const qtyInput = tr.querySelector('[name="item_qty[]"]');

        const w = parseBrNumber(widthInput?.value);
        const h = parseBrNumber(heightInput?.value);
        const q = Math.max(1, parseInt(qtyInput?.value || '1', 10) || 1);
        const area = (w > 0 && h > 0) ? Math.round(w * h * q * 100) / 100 : 0;
        const areaCell = tr.querySelector('.item-area-display');
        if (areaCell) {
          areaCell.textContent = area > 0 ? formatBr(area) : '-';
        }

        const unitInput = tr.querySelector('[name="item_price_m2[]"]');
        const priceInput = tr.querySelector('[name="item_price[]"]');
        const isDimOrQty = Boolean(
          changedTarget &&
            (changedTarget === widthInput || changedTarget === heightInput || changedTarget === qtyInput)
        );

        if (unitInput && priceInput) {
          if (changedTarget === unitInput) {
            tr.dataset.priceSource = 'unit';
            if (area > 0) {
              const unitVal = parseBrNumber(unitInput.value);
              priceInput.value = unitInput.value.trim()
                ? formatBr(roundUpPrice(unitVal * area))
                : '';
            }
          } else if (changedTarget === priceInput) {
            tr.dataset.priceSource = 'total';
            if (area > 0) {
              const totalVal = parseBrNumber(priceInput.value);
              unitInput.value = (priceInput.value.trim() && totalVal > 0)
                ? formatBr(totalVal / area)
                : '';
            } else {
              unitInput.value = '';
            }
          } else if (isDimOrQty) {
            if (area > 0 && unitInput.value.trim() !== '') {
              const unitVal = parseBrNumber(unitInput.value);
              if (unitVal > 0) {
                priceInput.value = formatBr(roundUpPrice(unitVal * area));
              }
            }
          } else if (tr.dataset.priceSource === 'unit' && unitInput.value.trim() !== '') {
            if (area > 0) {
              const unitVal = parseBrNumber(unitInput.value);
              priceInput.value = formatBr(roundUpPrice(unitVal * area));
            }
          } else if (document.activeElement !== unitInput) {
            const totalVal = parseBrNumber(priceInput.value);
            unitInput.value = (area > 0 && totalVal > 0) ? formatBr(totalVal / area) : '';
          }
        }

        tableTotal += parseBrNumber(priceInput?.value);
      });

      const subEl = card.querySelector('.table-subtotal-display');
      if (subEl) subEl.textContent = 'R$ ' + formatBr(tableTotal);
      const tTitle = card.querySelector('[name="table_title[]"]')?.value?.trim() || `Tabela ${cardIdx + 1}`;
      const tRole = card.querySelector('.table-role-select')?.value === 'option' ? 'option' : 'main';
      tableSummaries.push({ title: tTitle, role: tRole, subtotal: tableTotal });
      grandTotal += tableTotal;
    });

    updateTablesSummaryDisplay(tableSummaries, grandTotal);
  }

  function updateTablesSummaryDisplay(tableSummaries, grandTotal) {
    const optionTables = tableSummaries.filter((t) => t.role === 'option');
    const mainTables = tableSummaries.filter((t) => t.role !== 'option');
    const panel = document.getElementById('options-summary-panel');
    const defaultSticky = document.getElementById('sticky-default-totals');
    const optionsSticky = document.getElementById('sticky-options-totals');

    if (optionTables.length === 0) {
      if (panel) {
        panel.style.display = 'none';
        panel.innerHTML = '';
      }
      if (defaultSticky) defaultSticky.style.display = '';
      if (optionsSticky) {
        optionsSticky.style.display = 'none';
        optionsSticky.innerHTML = '';
      }
      updatePaymentSummaryDisplay(grandTotal);
      return;
    }

    const baseTotal = mainTables.reduce((acc, t) => acc + t.subtotal, 0);
    const baseLabel = mainTables.map((t) => t.title).join(' + ');
    const { entryPct, installments, discPct } = getPaymentParams();

    const rowsHtml = optionTables
      .map((opt, idx) => {
        const scTotal = baseTotal + opt.subtotal;
        const scLabel = baseLabel ? `${baseLabel} + ${opt.title}` : opt.title;
        const entryVal = scTotal * (entryPct / 100);
        const remVal = Math.max(0, scTotal - entryVal);
        const cashVal = Math.max(0, scTotal * (1 - Math.min(100, discPct) / 100));
        const entryText = entryPct <= 0
          ? `${installments}x de R$ ${formatBr(scTotal / installments)}`
          : installments > 1
            ? `R$ ${formatBr(entryVal)} (+ ${installments}x de R$ ${formatBr(remVal / installments)})`
            : `R$ ${formatBr(entryVal)}`;

        return `
          <div class="options-summary-row">
            <div class="options-summary-title">
              <span class="options-summary-badge">Opção ${idx + 1}</span>
              <span>${escapeHtml(scLabel)}</span>
            </div>
            <div class="options-summary-values">
              <strong>R$ ${formatBr(scTotal)}</strong>
              <span class="options-summary-sub">Entrada: ${escapeHtml(entryText)}</span>
              <span class="options-summary-sub">À Vista: R$ ${formatBr(cashVal)}</span>
            </div>
          </div>
        `;
      })
      .join('');

    if (panel) {
      panel.innerHTML = `
        <div class="options-summary-header">
          <strong>Resumo das Opções (Tabela Principal + Variações)</strong>
          <span>Estes cenários serão exibidos automaticamente na proposta e nos arquivos PDF/Word.</span>
        </div>
        <div class="options-summary-list">${rowsHtml}</div>
      `;
      panel.style.display = '';
    }

    if (defaultSticky) defaultSticky.style.display = 'none';
    if (optionsSticky) {
      optionsSticky.innerHTML = optionTables
        .map((opt, idx) => {
          const scTotal = baseTotal + opt.subtotal;
          return `<div title="${escapeHtml(opt.title)}">Opção ${idx + 1}: <strong>R$ ${formatBr(scTotal)}</strong></div>`;
        })
        .join('');
      optionsSticky.style.display = '';
    }
  }

  function updatePaymentSummaryDisplay(grandTotal) {
    const { entryPct, installments, discPct, customCashRaw } = getPaymentParams();
    const hasManualTotal = Boolean(customCashRaw && String(customCashRaw).trim() !== '');
    const effectiveTotal = hasManualTotal ? parseBrNumber(customCashRaw) : grandTotal;

    const entryVal = effectiveTotal * (entryPct / 100);
    const remVal = Math.max(0, effectiveTotal - entryVal);
    const cashVal = Math.max(0, effectiveTotal * (1 - Math.min(100, discPct) / 100));

    const totalEl = document.getElementById('live-total-display');
    const entryLabelEl = document.getElementById('live-entry-label');
    const entryEl = document.getElementById('live-entry-display');
    const cashEl = document.getElementById('live-cash-display');
    if (totalEl) totalEl.textContent = 'R$ ' + formatBr(effectiveTotal);
    if (entryEl) {
      if (entryPct <= 0) {
        if (entryLabelEl) entryLabelEl.textContent = 'Parcelado:';
        const vezWord = installments === 1 ? 'vez' : 'vezes';
        entryEl.textContent = `${installments} ${vezWord} de R$ ${formatBr(effectiveTotal / installments)}`;
      } else {
        if (entryLabelEl) entryLabelEl.textContent = 'Entrada:';
        entryEl.textContent = installments > 1
          ? `R$ ${formatBr(entryVal)} (+ ${installments}x de R$ ${formatBr(remVal / installments)})`
          : 'R$ ' + formatBr(entryVal);
      }
    }
    if (cashEl) {
      cashEl.textContent = 'R$ ' + formatBr(cashVal);
    }
  }

  function toggleCardDimensionColumns(card) {
    if (!card) return;
    const toggle = card.querySelector('.table-dims-toggle');
    const hidden = card.querySelector('.table-has-dims-hidden');
    const show = toggle ? toggle.checked : true;
    if (hidden) hidden.value = show ? '1' : '0';
    card.querySelectorAll('.dim-col').forEach(function (el) {
      el.style.display = show ? '' : 'none';
    });
  }

  function updateRemoveTableButtons() {
    if (!tablesContainer) return;
    const cards = tablesContainer.querySelectorAll('.proposal-table-card');
    const canRemove = cards.length > 1;
    cards.forEach(function (card) {
      const btn = card.querySelector('.remove-table-btn');
      if (btn) btn.style.display = canRemove ? '' : 'none';
    });
  }

  function createProposalItemRow(tableKey, tbody, itemData) {
    const nextOrder = itemData?.order ?? (tbody.querySelectorAll('tr').length + 1);
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td class="col-item">
        <input type="hidden" name="item_table_key[]" value="${tableKey}">
        <input type="text" class="input-inline" name="item_order[]" value="${nextOrder}" min="1" inputmode="numeric" data-integer-only="1" autocomplete="off">
      </td>
      <td class="dim-col col-dim"><input type="text" class="input-inline" name="item_width[]" placeholder="0,000" data-thousands="3" inputmode="decimal" autocomplete="off"></td>
      <td class="dim-col col-dim"><input type="text" class="input-inline" name="item_height[]" placeholder="0,000" data-thousands="3" inputmode="decimal" autocomplete="off"></td>
      <td class="col-qty"><input type="number" class="input-inline" name="item_qty[]" value="${itemData?.quantity ?? 1}" min="1" step="1" autocomplete="off"></td>
      <td class="dim-col col-area"><span class="area-pill item-area-display">-</span></td>
      <td class="col-desc"><textarea class="input-inline" name="item_desc[]" rows="3" placeholder="Descrição detalhada do item ou serviço" autocomplete="off"></textarea></td>
      <td class="dim-col col-unit-m2"><input type="text" class="input-inline input-unit-m2" name="item_price_m2[]" placeholder="0,00" data-thousands="2" inputmode="decimal" autocomplete="off" title="Guia de valor por m² (calculado automaticamente ou editável para calcular o Valor Total)"></td>
      <td class="col-price"><input type="text" class="input-inline" name="item_price[]" placeholder="0,00" data-thousands="2" inputmode="decimal" autocomplete="off"></td>
      <td class="col-act"><button type="button" class="btn-icon-remove remove-row-btn" title="Remover item">×</button></td>
    `;
    if (itemData) {
      tr.querySelector('[name="item_width[]"]').value = itemData.width || '';
      tr.querySelector('[name="item_height[]"]').value = itemData.height || '';
      tr.querySelector('[name="item_desc[]"]').value = itemData.description || '';
      tr.querySelector('[name="item_price[]"]').value = itemData.total_price || '0,00';
    }
    return tr;
  }

  let tableKeySeq = 100;
  function createProposalTableCard() {
    tableKeySeq += 1;
    const tKey = `new_${Date.now()}_${tableKeySeq}`;
    const cardCount = tablesContainer.querySelectorAll('.proposal-table-card').length + 1;
    const card = document.createElement('div');
    card.className = 'proposal-table-card';
    card.dataset.tableKey = tKey;
    card.innerHTML = `
      <input type="hidden" name="table_key[]" value="${tKey}">
      <input type="hidden" name="table_has_dims[]" class="table-has-dims-hidden" value="1">
      <div class="table-meta-bar">
        <div class="table-meta-field">
          <label>Título da Tabela</label>
          <input type="text" name="table_title[]" value="Tabela ${cardCount}" placeholder="Ex: Esquadrias, Pele de Vidro..." autocomplete="off">
        </div>
        <div class="table-meta-role">
          <label>Tipo</label>
          <select name="table_role[]" class="table-role-select" title="Principal entra na soma fixa de todas as opções; Variação/Opção cria um cenário alternativo">
            <option value="main" selected>Principal (soma fixa)</option>
            <option value="option">Variação / Opção</option>
          </select>
        </div>
        <label class="table-meta-toggle">
          <input type="checkbox" class="table-dims-toggle" checked>
          <span>Exibir Largura, Altura e m²</span>
        </label>
        <div class="actions-row">
          <button type="button" class="btn btn-sm table-paste-btn">Colar Planilha (Ctrl+V)</button>
          <label class="btn btn-sm" style="cursor:pointer;">
            Importar Planilha (.xlsx / .csv)
            <input type="file" class="table-import-file" accept=".xlsx,.csv,.tsv,.txt" hidden>
          </label>
          <button type="button" class="btn btn-sm btn-primary add-table-item-btn">+ Adicionar Item</button>
          <button type="button" class="btn btn-sm duplicate-table-btn" title="Duplicar esta tabela com todos os itens">Duplicar Tabela</button>
          <button type="button" class="btn btn-sm btn-danger-ghost remove-table-btn" title="Remover tabela">Remover Tabela</button>
        </div>
      </div>
      <div class="selector-strip table-paste-box" style="display:none;margin-bottom:12px;">
        <div class="selector-strip-head">
          <span class="comp-sublabel">Colar linhas do Excel / Google Sheets (Ctrl+V)</span>
          <button type="button" class="btn-icon-remove close-table-paste-btn" title="Fechar">×</button>
        </div>
        <div class="selector-strip-body">
          <textarea class="input-inline table-paste-textarea" rows="4" placeholder="Cole aqui as linhas copiadas do Excel (Item, Largura, Altura, Qtd, m², Descrição, Valor Total)"></textarea>
          <div class="actions-row" style="margin-top:8px;">
            <button type="button" class="btn btn-sm btn-primary apply-table-paste-btn">Aplicar nesta Tabela</button>
          </div>
        </div>
      </div>
      <div class="table-wrap">
        <table class="items-table">
          <thead>
            <tr>
              <th class="col-item">Item</th>
              <th class="dim-col col-dim">Largura</th>
              <th class="dim-col col-dim">Altura</th>
              <th class="col-qty">Qtd</th>
              <th class="dim-col col-area">m²</th>
              <th class="col-desc">Descrição</th>
              <th class="dim-col col-unit-m2">Valor / m² (R$)</th>
              <th class="col-price">Valor Total (R$)</th>
              <th class="col-act"></th>
            </tr>
          </thead>
          <tbody class="proposal-items-body"></tbody>
        </table>
      </div>
      <div class="table-card-footer">
        Subtotal desta tabela: <strong class="table-subtotal-display">R$ 0,00</strong>
      </div>
    `;
    const tbody = card.querySelector('.proposal-items-body');
    tbody.appendChild(createProposalItemRow(tKey, tbody));
    return card;
  }

  function duplicateProposalTableCard(sourceCard) {
    const newCard = createProposalTableCard();
    const newKey = newCard.dataset.tableKey;
    const srcTitle = sourceCard.querySelector('[name="table_title[]"]')?.value?.trim() || 'Tabela';
    const titleInput = newCard.querySelector('[name="table_title[]"]');
    if (titleInput) titleInput.value = `${srcTitle} (Cópia)`;

    const srcRole = sourceCard.querySelector('.table-role-select')?.value || 'main';
    const roleSelect = newCard.querySelector('.table-role-select');
    if (roleSelect) roleSelect.value = srcRole;

    const srcDims = sourceCard.querySelector('.table-dims-toggle')?.checked ?? true;
    const dimsToggle = newCard.querySelector('.table-dims-toggle');
    if (dimsToggle) dimsToggle.checked = srcDims;

    const newTbody = newCard.querySelector('.proposal-items-body');
    if (newTbody) {
      newTbody.innerHTML = '';
      sourceCard.querySelectorAll('.proposal-items-body tr').forEach((srcTr) => {
        const orderVal = srcTr.querySelector('[name="item_order[]"]')?.value || '';
        const qtyVal = srcTr.querySelector('[name="item_qty[]"]')?.value || '1';
        const row = createProposalItemRow(newKey, newTbody, {
          order: orderVal,
          width: srcTr.querySelector('[name="item_width[]"]')?.value || '',
          height: srcTr.querySelector('[name="item_height[]"]')?.value || '',
          quantity: qtyVal,
          description: srcTr.querySelector('[name="item_desc[]"]')?.value || '',
          total_price: srcTr.querySelector('[name="item_price[]"]')?.value || '',
        });
        const unitInput = row.querySelector('[name="item_price_m2[]"]');
        if (unitInput) {
          unitInput.value = srcTr.querySelector('[name="item_price_m2[]"]')?.value || '';
        }
        if (srcTr.dataset.priceSource) {
          row.dataset.priceSource = srcTr.dataset.priceSource;
        }
        newTbody.appendChild(row);
      });
      if (newTbody.children.length === 0) {
        newTbody.appendChild(createProposalItemRow(newKey, newTbody));
      }
    }

    sourceCard.insertAdjacentElement('afterend', newCard);
    toggleCardDimensionColumns(newCard);
    updateRemoveTableButtons();
    recalculateProposal();
    if (titleInput) {
      titleInput.focus();
      titleInput.select();
    }
    return newCard;
  }

  function applyImportedItems(items, targetCard) {
    if (!targetCard || !Array.isArray(items) || items.length === 0) return;
    const tbody = targetCard.querySelector('.proposal-items-body');
    const tKey = targetCard.dataset.tableKey || 't1';
    if (!tbody) return;
    const rows = Array.from(tbody.querySelectorAll('tr'));
    if (rows.length === 1) {
      const desc = rows[0].querySelector('[name="item_desc[]"]')?.value?.trim() || '';
      const price = rows[0].querySelector('[name="item_price[]"]')?.value?.trim() || '';
      if (!desc && !price) {
        rows[0].remove();
      }
    }
    items.forEach((item) => {
      tbody.appendChild(createProposalItemRow(tKey, tbody, item));
    });
    toggleCardDimensionColumns(targetCard);
    recalculateProposal();
  }

  async function postSpreadsheetImport(url, formData, targetCard) {
    const csrf = document.querySelector('[name="csrfmiddlewaretoken"]')?.value || '';
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'X-CSRFToken': csrf },
      body: formData,
    });
    const data = await resp.json();
    if (!resp.ok) {
      await PrumoModal.alert(data.error || 'Erro ao importar planilha.', 'Erro na importação');
      return;
    }
    if (!data.items || data.items.length === 0) {
      await PrumoModal.alert('Nenhum item válido encontrado na planilha ou texto colado.', 'Aviso');
      return;
    }
    applyImportedItems(data.items, targetCard);
  }

  if (tablesContainer) {
    const importUrl = tablesContainer.dataset.importUrl || '';

    tablesContainer.addEventListener('input', function (e) {
      if (e.target.closest('.proposal-items-body') || e.target.matches('[name="table_title[]"]')) {
        recalculateProposal(e.target);
      }
    });
    tablesContainer.addEventListener('change', function (e) {
      if (e.target.matches('.table-dims-toggle')) {
        toggleCardDimensionColumns(e.target.closest('.proposal-table-card'));
      } else if (e.target.matches('.table-role-select')) {
        recalculateProposal(e.target);
      } else if (e.target.matches('.table-import-file')) {
        const file = e.target.files?.[0];
        const card = e.target.closest('.proposal-table-card');
        if (file && card && importUrl) {
          const fd = new FormData();
          fd.append('file', file);
          postSpreadsheetImport(importUrl, fd, card).finally(() => {
            e.target.value = '';
          });
        }
      } else if (e.target.closest('.proposal-items-body')) {
        recalculateProposal(e.target);
      }
    });

    tablesContainer.addEventListener('click', async function (e) {
      const card = e.target.closest('.proposal-table-card');
      if (!card) return;

      if (e.target.closest('.add-table-item-btn')) {
        const tbody = card.querySelector('.proposal-items-body');
        const tKey = card.dataset.tableKey || 't1';
        if (tbody) {
          const newRow = createProposalItemRow(tKey, tbody);
          tbody.appendChild(newRow);
          toggleCardDimensionColumns(card);
          recalculateProposal();
          newRow.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          const dimsVisible = card.querySelector('.table-dims-toggle')?.checked ?? true;
          const focusEl = dimsVisible
            ? newRow.querySelector('[name="item_width[]"]')
            : newRow.querySelector('[name="item_desc[]"]');
          focusEl?.focus();
        }
        return;
      }

      if (e.target.closest('.duplicate-table-btn')) {
        duplicateProposalTableCard(card);
        return;
      }

      if (e.target.closest('.remove-table-btn')) {
        if (tablesContainer.querySelectorAll('.proposal-table-card').length > 1) {
          card.remove();
          updateRemoveTableButtons();
          recalculateProposal();
        }
        return;
      }

      if (e.target.closest('.table-paste-btn')) {
        const pasteBox = card.querySelector('.table-paste-box');
        const pasteTextarea = card.querySelector('.table-paste-textarea');
        let clipText = '';
        if (navigator.clipboard && navigator.clipboard.readText) {
          try {
            clipText = await navigator.clipboard.readText();
          } catch (err) {
            clipText = '';
          }
        }
        if (clipText && clipText.trim() && importUrl) {
          const fd = new FormData();
          fd.append('raw_text', clipText);
          await postSpreadsheetImport(importUrl, fd, card);
          if (pasteBox) pasteBox.style.display = 'none';
        } else if (pasteBox) {
          pasteBox.style.display = pasteBox.style.display === 'none' ? 'block' : 'none';
          if (pasteBox.style.display === 'block') pasteTextarea?.focus();
        }
        return;
      }

      if (e.target.closest('.apply-table-paste-btn')) {
        const pasteBox = card.querySelector('.table-paste-box');
        const pasteTextarea = card.querySelector('.table-paste-textarea');
        const raw = pasteTextarea?.value?.trim() || '';
        if (!raw || !importUrl) return;
        const fd = new FormData();
        fd.append('raw_text', raw);
        await postSpreadsheetImport(importUrl, fd, card);
        if (pasteTextarea) pasteTextarea.value = '';
        if (pasteBox) pasteBox.style.display = 'none';
        return;
      }

      if (e.target.closest('.close-table-paste-btn')) {
        const pasteBox = card.querySelector('.table-paste-box');
        if (pasteBox) pasteBox.style.display = 'none';
      }
    });

    if (addTableBtn) {
      addTableBtn.addEventListener('click', function () {
        const newCard = createProposalTableCard();
        tablesContainer.appendChild(newCard);
        toggleCardDimensionColumns(newCard);
        updateRemoveTableButtons();
        recalculateProposal();
        newCard.querySelector('[name="table_title[]"]')?.focus();
      });
    }

    document.querySelector('[name="entry_percent"]')?.addEventListener('input', recalculateProposal);
    document.querySelector('[name="installments_count"]')?.addEventListener('input', recalculateProposal);
    document.querySelector('[name="cash_discount_percent"]')?.addEventListener('input', recalculateProposal);
    document.querySelector('[name="custom_cash_value"]')?.addEventListener('input', recalculateProposal);

    tablesContainer.querySelectorAll('.proposal-table-card').forEach(toggleCardDimensionColumns);
    updateRemoveTableButtons();
    recalculateProposal();
  }

  const paymentStepForm = document.getElementById('proposal-payment-form');
  if (paymentStepForm) {
    const paymentTotal = parseFloat(paymentStepForm.dataset.proposalTotal || '0') || 0;
    const optSummaryPanel = document.getElementById('payment-options-summary');
    const optSticky = document.getElementById('sticky-options-totals');
    const defSticky = document.getElementById('sticky-default-totals');

    const recalcPaymentStep = () => {
      const { entryPct, installments, discPct, customCashRaw } = getPaymentParams();
      const hasManualTotal = Boolean(customCashRaw && String(customCashRaw).trim() !== '');
      updatePaymentSummaryDisplay(paymentTotal);

      const optRows = paymentStepForm.querySelectorAll('.payment-option-row[data-scenario-total]');
      if (optSummaryPanel) optSummaryPanel.style.display = hasManualTotal ? 'none' : '';
      if (optSticky) optSticky.style.display = (optRows.length > 0 && !hasManualTotal) ? '' : 'none';
      if (defSticky) defSticky.style.display = (optRows.length > 0 && !hasManualTotal) ? 'none' : '';

      if (optRows.length > 0 && !hasManualTotal) {
        optRows.forEach((row) => {
          const scTotal = parseFloat(row.dataset.scenarioTotal || '0') || 0;
          const entryVal = scTotal * (entryPct / 100);
          const remVal = Math.max(0, scTotal - entryVal);
          const cashVal = Math.max(0, scTotal * (1 - Math.min(100, discPct) / 100));
          const entrySpan = row.querySelector('.payment-option-entry');
          const cashSpan = row.querySelector('.payment-option-cash');
          if (entrySpan) {
            entrySpan.textContent = entryPct <= 0
              ? `${installments}x de R$ ${formatBr(scTotal / installments)}`
              : installments > 1
                ? `R$ ${formatBr(entryVal)} (+ ${installments}x de R$ ${formatBr(remVal / installments)})`
                : `R$ ${formatBr(entryVal)}`;
          }
          if (cashSpan) {
            cashSpan.textContent = `R$ ${formatBr(cashVal)}`;
          }
        });
      }
    };
    ['entry_percent', 'installments_count', 'cash_discount_percent', 'custom_cash_value'].forEach((name) => {
      paymentStepForm.querySelector(`[name="${name}"]`)?.addEventListener('input', recalcPaymentStep);
    });
    recalcPaymentStep();
  }

  document.addEventListener('click', function (e) {
    const rmBtn = e.target.closest('.remove-row-btn');
    if (rmBtn) {
      (rmBtn.closest('tr') || rmBtn.closest('.var-field-card'))?.remove();
      recalculateProposal();
    }
  });

  // Paginação real A4 no preview da proposta e da Ordem de Serviço
  function paginateA4Preview() {
    const pagesContainer = document.getElementById('a4-pages-container');
    const sourceContent = document.getElementById('a4-source-content');
    if (!pagesContainer || !sourceContent) return;

    pagesContainer.innerHTML = '';
    const refCode = pagesContainer.dataset.refCode || '';
    const headerLabel = pagesContainer.dataset.headerLabel || `Ref.: Proposta Técnica/Comercial. nº ${refCode}`;
    const flowMode = pagesContainer.dataset.flowMode || 'proposal';
    const pages = [];

    const createPage = (extraClass = '') => {
      const page = document.createElement('article');
      page.className = extraClass ? `a4-page ${extraClass}` : 'a4-page';
      page.innerHTML = `
        <div class="a4-page-header">
          <div class="a4-ref"></div>
          <div class="a4-page-num"></div>
        </div>
        <div class="a4-page-body"></div>
      `;
      page.querySelector('.a4-ref').textContent = headerLabel;
      pagesContainer.appendChild(page);
      pages.push(page);
      return page;
    };

    const getMaxBodyHeight = (pageEl) => {
      const headerEl = pageEl.querySelector('.a4-page-header');
      const style = getComputedStyle(pageEl);
      const padV = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
      const headerMarginB = headerEl ? (parseFloat(getComputedStyle(headerEl).marginBottom) || 0) : 0;
      const headerH = headerEl ? headerEl.offsetHeight + headerMarginB : 0;
      return pageEl.clientHeight - padV - headerH - 2;
    };

    const appendBlocksPaginated = (blocksToAppend, initialPage, pageClass = '') => {
      let currentPage = initialPage || createPage(pageClass);
      let currentBody = currentPage.querySelector('.a4-page-body');
      let maxH = getMaxBodyHeight(currentPage);

      blocksToAppend.forEach((block) => {
        if (block.classList.contains('a4-table-block')) {
          const origTable = block.querySelector('table.a4-table');
          if (!origTable) return;
          const thead = origTable.querySelector('thead');
          const rows = Array.from(origTable.querySelectorAll('tbody tr'));

          const startNewTableChunk = () => {
            const wrap = document.createElement('div');
            wrap.className = 'a4-table-block';
            const tbl = document.createElement('table');
            tbl.className = 'a4-table';
            if (thead) tbl.appendChild(thead.cloneNode(true));
            const tbody = document.createElement('tbody');
            tbl.appendChild(tbody);
            wrap.appendChild(tbl);
            currentBody.appendChild(wrap);
            return { wrap, tbody };
          };

          let chunk = startNewTableChunk();
          if (currentBody.offsetHeight > maxH && currentBody.children.length > 1) {
            chunk.wrap.remove();
            currentPage = createPage(pageClass);
            currentBody = currentPage.querySelector('.a4-page-body');
            maxH = getMaxBodyHeight(currentPage);
            chunk = startNewTableChunk();
          }
          rows.forEach((row) => {
            const clonedRow = row.cloneNode(true);
            chunk.tbody.appendChild(clonedRow);
            if (currentBody.offsetHeight > maxH) {
              chunk.tbody.removeChild(clonedRow);
              if (chunk.tbody.children.length === 0) {
                chunk.wrap.remove();
              }
              if (currentBody.children.length > 0) {
                currentPage = createPage(pageClass);
                currentBody = currentPage.querySelector('.a4-page-body');
                maxH = getMaxBodyHeight(currentPage);
              }
              chunk = startNewTableChunk();
              chunk.tbody.appendChild(clonedRow);
            }
          });
          return;
        }

        const clone = block.cloneNode(true);
        currentBody.appendChild(clone);
        if (currentBody.offsetHeight > maxH && currentBody.children.length > 1) {
          currentBody.removeChild(clone);
          currentPage = createPage(pageClass);
          currentBody = currentPage.querySelector('.a4-page-body');
          maxH = getMaxBodyHeight(currentPage);
          currentBody.appendChild(clone);
        }
      });
    };

    const blocks = Array.from(sourceContent.children);
    if (flowMode === 'continuous') {
      const singlePage = createPage();
      const singleBody = singlePage.querySelector('.a4-page-body');

      blocks.forEach((block) => {
        singleBody.appendChild(block.cloneNode(true));
      });

      const fits = () => singleBody.scrollHeight <= getMaxBodyHeight(singlePage);

      if (!fits()) {
        singlePage.classList.add('a4-os-compact-1');
      }
      if (!fits()) {
        singlePage.classList.remove('a4-os-compact-1');
        singlePage.classList.add('a4-os-compact-2');
      }

      const maxH = getMaxBodyHeight(singlePage);
      if (!fits()) {
        if (singleBody.scrollHeight * 0.86 <= maxH) {
          let low = 0.86;
          let high = 1.0;
          for (let i = 0; i < 8; i++) {
            const mid = (low + high) / 2;
            singleBody.style.transformOrigin = 'top left';
            singleBody.style.width = `${(100 / mid).toFixed(3)}%`;
            singleBody.style.transform = `scale(${mid.toFixed(4)})`;
            if (singleBody.scrollHeight * mid <= maxH) {
              low = mid;
            } else {
              high = mid;
            }
          }
          singleBody.style.transformOrigin = 'top left';
          singleBody.style.width = `${(100 / low).toFixed(3)}%`;
          singleBody.style.transform = `scale(${low.toFixed(4)})`;
        } else {
          pagesContainer.innerHTML = '';
          pages.length = 0;
          appendBlocksPaginated(blocks, createPage('a4-os-compact-1'), 'a4-os-compact-1');
        }
      } else {
        const remaining = maxH - singleBody.scrollHeight;
        if (remaining > 12) {
          const rows = singleBody.querySelectorAll('.a4-table tbody tr');
          const rowCount = rows.length;
          if (rowCount > 0) {
            let extraPerSide = Math.min(14, Math.floor((remaining - 8) / (rowCount * 2)));
            const cells = Array.from(singleBody.querySelectorAll('.a4-table tbody td'));
            const basePads = cells.map((td) => {
              const cs = window.getComputedStyle(td);
              return {
                top: parseFloat(cs.paddingTop) || 3,
                bottom: parseFloat(cs.paddingBottom) || 3,
              };
            });
            while (extraPerSide >= 1) {
              cells.forEach((td, idx) => {
                td.style.paddingTop = `${basePads[idx].top + extraPerSide}px`;
                td.style.paddingBottom = `${basePads[idx].bottom + extraPerSide}px`;
              });
              if (fits()) break;
              extraPerSide = Math.floor(extraPerSide / 2);
            }
            if (extraPerSide < 1) {
              cells.forEach((td) => {
                td.style.paddingTop = '';
                td.style.paddingBottom = '';
              });
            }
          }
        }
      }
    } else {
      const tableIdx = blocks.findIndex((b) => b.classList.contains('a4-table-block'));
      const scopeBlocks = tableIdx === -1 ? blocks : blocks.slice(0, tableIdx);
      const postScopeBlocks = tableIdx === -1 ? [] : blocks.slice(tableIdx);

      // Página 1: obrigatoriamente todo o escopo da proposta em 1 página
      const scopePage = createPage();
      const scopeBody = scopePage.querySelector('.a4-page-body');
      const scopeMaxH = getMaxBodyHeight(scopePage);

      scopeBlocks.forEach((block) => {
        scopeBody.appendChild(block.cloneNode(true));
      });

      if (scopeBody.scrollHeight > scopeMaxH) {
        scopeBody.classList.add('a4-scope-compact');
      }

      if (scopeBody.scrollHeight > scopeMaxH) {
        let low = 0.55;
        let high = 1.0;
        for (let i = 0; i < 8; i++) {
          const mid = (low + high) / 2;
          scopeBody.style.transformOrigin = 'top left';
          scopeBody.style.width = `${(100 / mid).toFixed(3)}%`;
          scopeBody.style.transform = `scale(${mid.toFixed(4)})`;
          if (scopeBody.scrollHeight * mid <= scopeMaxH) {
            low = mid;
          } else {
            high = mid;
          }
        }
        scopeBody.style.transformOrigin = 'top left';
        scopeBody.style.width = `${(100 / low).toFixed(3)}%`;
        scopeBody.style.transform = `scale(${low.toFixed(4)})`;
      }

      // Página 2 em diante: tabela de itens e assinaturas
      if (postScopeBlocks.length > 0) {
        appendBlocksPaginated(postScopeBlocks, createPage());
      }
    }

    const totalPages = pages.length;
    pages.forEach((p, idx) => {
      const numEl = p.querySelector('.a4-page-num');
      if (numEl) numEl.textContent = `${idx + 1}-${totalPages}`;
    });

    sourceContent.style.display = 'none';
  }

  paginateA4Preview();
  if (document.getElementById('a4-pages-container')) {
    window.addEventListener('load', paginateA4Preview);
  }
})();
