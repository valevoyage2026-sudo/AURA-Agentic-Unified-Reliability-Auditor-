import React, { useEffect, useState } from 'react';
import { fetchLogoBlobUrl } from '../../services/apiClient';
import { useAuraStore } from '../../store/useAuraStore';

export const OrgLogo: React.FC<{ className?: string }> = ({ className = 'h-6 w-auto max-w-[96px] object-contain' }) => {
  const logoUrl = useAuraStore((s) => s.organization?.logo_url);
  const orgName = useAuraStore((s) => s.organization?.name);
  const [src, setSrc] = useState<string | null>(null);

  useEffect(() => {
    if (!logoUrl) { setSrc(null); return; }
    let blob: string | null = null;
    let cancelled = false;
    fetchLogoBlobUrl().then((url) => {
      blob = url;
      if (cancelled && url) URL.revokeObjectURL(url);
      else if (!cancelled) setSrc(url);
    }).catch(() => {});
    return () => { cancelled = true; if (blob) URL.revokeObjectURL(blob); };
  }, [logoUrl]);

  return src ? <img src={src} alt={`${orgName ?? 'Organization'} logo`} className={className} /> : null;
};
