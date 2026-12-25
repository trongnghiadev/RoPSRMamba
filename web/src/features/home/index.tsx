import { Loading, Notice, PageHead } from "@/components/Common";
import { Grid } from "@/components/Card";
import { Go } from "@/components/Link";
import { groups, SIGN_IN } from "@/lib/pages";
import { useSession } from "@/lib/session";
import { Glance } from "./Glance";
import { Panels } from "./Panels";

export default function Home() {
  const { me, ready } = useSession();
  if (!ready) return <Loading />;
  if (!me) return <Go href={SIGN_IN.href} />;
  const open = groups(me.permissions).flatMap((g) => g.pages);
  return (
    <>
      <PageHead title={`Xin chào ${me.name}`} about="Tình hình lúc mở trang này. Bấm một thẻ để vào việc đó." />
      {open.length === 0 && <Notice>Tài khoản này chưa có trang nào dùng được. Đăng xuất rồi chọn tài khoản khác.</Notice>}
      <Grid role="list" className={open.length === 5 || open.length === 6 ? "@min-[54rem]/content:grid-cols-3" : undefined}>
        {open.map((p) => <div role="listitem" key={p.href}><Glance page={p} org={me.org_id} /></div>)}
      </Grid>
      <Panels me={me} />
    </>
  );
}
