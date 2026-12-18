import { useEffect, useRef, useState } from 'react';
import { Alert, App, Button, Collapse, Modal, Space, Typography } from 'antd';
import { api, type WildModel, type WildModelAction, type WildModelResult } from '../api';

function label(model: WildModel) {
  return model.version + (model.kind === 'general' ? ' · 通用' : ' · 专项');
}

function details(value: unknown) {
  return <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(value, null, 2)}</pre>;
}

export function WildModelLibrary({ disabled }: { disabled: boolean }) {
  const { message } = App.useApp();
  const [library, setLibrary] = useState<Extract<WildModelResult, { ok: true }>>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const selected = library?.models.find(m => m.id === library.selected_id);

  const apply = async (action: WildModelAction) => {
    setBusy(true);
    setError('');
    try {
      const result = await api.wildModels(action);
      if (!result.ok) {
        setError(result.error);
        return;
      }
      setLibrary(result);
      if (action instanceof File) {
        message.success('模型已导入，当前选择未变。请查看评测后手动启用。');
      } else if (action.action === 'select') {
        message.success('已启用狂野模型');
        setOpen(false);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取狂野模型失败');
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => { void apply({ action: 'list' }); }, []);

  return (
    <Space direction="vertical" style={{ width: '100%' }}>
      <Space wrap>
        <span className="hs-eyebrow">狂野模型</span>
        <span>{selected && !('error' in selected) ? label(selected) :
          library?.selected_id ? '现用模型缺失或损坏' : '尚未启用'}</span>
        <Button disabled={disabled || busy} onClick={() => { setOpen(true); void apply({ action: 'list' }); }}>
          导入与选择
        </Button>
      </Space>
      {!open && error && <Alert type="error" showIcon message={error} />}
      <Modal open={open} title="狂野模型" footer={null} closable={!busy}
        onCancel={() => !busy && setOpen(false)} width={620}>
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <Typography.Text>请选择可信来源的 .hsm 模型包。导入后可查看训练与评测信息，启用时会重新校验。</Typography.Text>
          <input hidden type="file" accept=".hsm" ref={input} onChange={event => {
            const file = event.target.files?.[0];
            event.target.value = '';
            if (file) void apply(file);
          }} />
          <Button loading={busy} disabled={disabled} onClick={() => input.current?.click()}>导入模型包</Button>
          {error && <Alert type="error" showIcon message={error} />}
          {library?.models.map(model => 'error' in model ?
            <Alert key={model.id} type="error" message={model.error} /> :
            <Space key={model.id} direction="vertical" style={{ width: '100%', overflowWrap: 'anywhere' }}>
              <Space wrap>
                <strong>{label(model)}</strong>
                {model.id === library.selected_id ? <Typography.Text type="success">现用</Typography.Text> :
                  <Button type="primary" disabled={disabled || busy}
                    onClick={() => void apply({ action: 'select', id: model.id })}>启用此版本</Button>}
              </Space>
              {model.deck_code && <Typography.Text copyable={{ text: model.deck_code }}>适用套牌 {model.deck_code}</Typography.Text>}
              <div>格式 {model.schema} · 卡牌构建 {model.card_build} · 词表 {model.vocab_size} 项 · 训练 {model.training.games} 局</div>
              <Collapse size="small" items={[
                { key: 'training', label: '训练信息与校验值', children: details({
                  ...model.training, sha256: model.sha256, vocab_sha256: model.vocab_sha256,
                }) },
                { key: 'report', label: model.evaluation ? '查看评测报告' : '未附评测报告',
                  collapsible: model.evaluation ? 'header' : 'disabled', children: details(model.evaluation) },
              ]} />
            </Space>)}
        </Space>
      </Modal>
    </Space>
  );
}
