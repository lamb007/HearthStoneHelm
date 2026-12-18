import { useEffect, useState } from 'react';
import { Alert, App, Button, Input, Modal, Popconfirm, Select, Space, Typography } from 'antd';
import { api, type WildDeckAction, type WildDeckResult } from '../api';

type Failure = Extract<WildDeckResult, { ok: false }>;

function Problems({ result }: { result: Failure }) {
  return (
    <Alert type="error" showIcon message={result.error} description={
      result.missing?.map(card => {
        const zones = [
          result.main?.includes(card.dbf_id) && '主牌',
          result.side?.includes(card.dbf_id) && '备牌',
          result.owners?.includes(card.dbf_id) && '归属卡',
        ].filter(Boolean).join('、');
        return (
          <div key={card.dbf_id} style={{ marginTop: 8 }}>
            <strong>{zones} · {card.name} · {card.status}</strong>
            <div>{card.card_id} DBF {card.dbf_id} {card.text}</div>
          </div>
        );
      })
    } />
  );
}

export function WildDeckLibrary({ disabled }: { disabled: boolean }) {
  const { message } = App.useApp();
  const [library, setLibrary] = useState<Extract<WildDeckResult, { ok: true }>>();
  const [error, setError] = useState<Failure>();
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<{ id?: string; name: string; code: string }>();
  const locked = disabled || busy;

  const apply = async (body: WildDeckAction) => {
    setBusy(true);
    setError(undefined);
    try {
      const result = await api.wildDecks(body);
      if (!result.ok) {
        setError(result);
        return;
      }
      setLibrary(result);
      setDraft(undefined);
      if (body.action === 'save') {
        message.success(body.id ? '已更新套牌' : '已导入，请在套牌库中手动选定');
      }
    } catch (err) {
      setError({ ok: false, error: err instanceof Error ? err.message : '读取套牌库失败' });
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => { void apply({ action: 'list' }); }, []);

  return (
    <Space direction="vertical" style={{ width: '100%' }}>
      <Space wrap>
        <span className="hs-eyebrow">狂野套牌库</span>
        <Select
          aria-label="选定只读提示套牌"
          placeholder="请选择个人套牌"
          style={{ width: 220 }}
          value={library?.selected_id ?? undefined}
          loading={busy}
          disabled={locked}
          options={library?.decks.map(d => ({
            value: d.id, label: d.name + (d.format === 1 ? ' · 狂野格式' : ' · 标准格式'),
          }))}
          onChange={id => void apply({ action: 'select', id })}
        />
        <Button disabled={locked} onClick={() => {
          setError(undefined);
          setDraft({ name: '', code: '' });
        }}>导入套牌</Button>
      </Space>
      {library?.decks.length ? (
        <div style={{ maxHeight: 140, overflowY: 'auto' }}>
          {library.decks.map(deck => (
            <div key={deck.id} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Typography.Text ellipsis style={{ flex: 1 }}>{deck.name}</Typography.Text>
              <Typography.Text copyable={{ text: deck.code }}>复制代码</Typography.Text>
              <Button type="link" disabled={locked} onClick={() => {
                setError(undefined);
                setDraft({ id: deck.id, name: deck.name, code: deck.code });
              }}>查看 / 修改</Button>
              <Popconfirm title={'删除《' + deck.name + '》？'}
                onConfirm={() => apply({ action: 'delete', id: deck.id })}>
                <Button type="text" danger disabled={locked}>删除</Button>
              </Popconfirm>
            </div>
          ))}
        </div>
      ) : <Typography.Text type="secondary">可导入标准或狂野格式的套牌。请另行启用狂野模型。</Typography.Text>}
      {!draft && error && <Problems result={error} />}
      <Modal open={Boolean(draft)} title={draft?.id ? '修改套牌' : '导入个人套牌'}
        okText="校验并保存" confirmLoading={busy} okButtonProps={{ disabled }}
        cancelButtonProps={{ disabled: busy }} closable={!busy}
        onCancel={() => { if (!busy) { setDraft(undefined); setError(undefined); } }}
        onOk={() => draft && apply({ action: 'save', ...draft })}>
        {draft && <Space direction="vertical" style={{ width: '100%' }}>
          <Input aria-label="套牌名称" placeholder="套牌名称" value={draft.name} disabled={busy}
            onChange={e => setDraft({ ...draft, name: e.target.value })} />
          <Input.TextArea aria-label="套牌代码" placeholder="粘贴代码或炉石导出的完整文本"
            value={draft.code} rows={5} disabled={busy}
            onChange={e => setDraft({ ...draft, code: e.target.value })} />
          {error && <Problems result={error} />}
        </Space>}
      </Modal>
    </Space>
  );
}
