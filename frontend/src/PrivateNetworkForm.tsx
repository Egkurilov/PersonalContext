import { useEffect, useState, type FormEvent } from "react";
import type { Config, Settings } from "./privateNetworkApi";

type Fields = Omit<Settings, "peers"> & { peers: string };
const empty: Fields = { address: "", hostname: "", port: 18443, peers: "", cert: "", key: "" };

export function PrivateNetworkForm({ config, busy, save }: {
  config: Config; busy: boolean; save: (settings: Settings, passphrase: string) => void;
}) {
  const [fields, setFields] = useState<Fields>(empty);
  useEffect(() => {
    setFields(config.settings ? { ...config.settings, peers: config.settings.peers.join(", ") } : empty);
  }, [config.revision]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = event.currentTarget.elements.namedItem("passphrase") as HTMLInputElement;
    const passphrase = input.value;
    input.value = "";
    save({ ...fields, peers: fields.peers.split(",").map((item) => item.trim()).filter(Boolean) }, passphrase);
  }

  return <form onSubmit={submit} className="network-form">
    <label htmlFor="lan-address">Адрес этого компьютера в сети</label>
    <input id="lan-address" value={fields.address} placeholder="192.168.1.2" required
      onChange={(event) => setFields({ ...fields, address: event.target.value })} />
    <label htmlFor="lan-hostname">Имя в сертификате</label>
    <input id="lan-hostname" value={fields.hostname} placeholder="pc.example.test" required
      onChange={(event) => setFields({ ...fields, hostname: event.target.value })} />
    <label htmlFor="lan-port">Порт HTTPS</label>
    <input id="lan-port" type="number" min="1" max="65535" value={fields.port} required
      onChange={(event) => setFields({ ...fields, port: Number(event.target.value) })} />
    <label htmlFor="lan-peers">Разрешённые подсети через запятую</label>
    <input id="lan-peers" value={fields.peers} placeholder="192.168.1.0/24" required
      onChange={(event) => setFields({ ...fields, peers: event.target.value })} />
    <label htmlFor="lan-cert">Имя файла сертификата PEM</label>
    <input id="lan-cert" value={fields.cert} placeholder="cert.pem" required
      onChange={(event) => setFields({ ...fields, cert: event.target.value })} />
    <label htmlFor="lan-key">Имя файла зашифрованного ключа PEM</label>
    <input id="lan-key" value={fields.key} placeholder="key.pem" required
      onChange={(event) => setFields({ ...fields, key: event.target.value })} />
    <label htmlFor="lan-passphrase">Пароль ключа</label>
    <input id="lan-passphrase" name="passphrase" type="password" autoComplete="off" required />
    <button type="submit" disabled={busy || config.enabled}>Сохранить настройки</button>
  </form>;
}
