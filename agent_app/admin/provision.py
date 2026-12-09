"""Create the reserved account from a private server console."""

import warnings
from getpass import GetPassWarning, getpass

from ..auth import service
from . import ADMIN_USERNAME


def create_admin(password: str) -> None:
    service.validate_registration_password(password)
    with service.transaction() as db:
        existing = db.execute('SELECT username FROM users WHERE username_key=?', (ADMIN_USERNAME,)).fetchone()
        if existing:
            if existing['username'] == ADMIN_USERNAME:
                raise service.AuthError('admin 账号已存在，请使用现有账号登录。')
            raise service.AuthError('已有账号占用 admin 的大小写变体，请由服务器维护人员核实该账号。')
        service._insert_user(db, ADMIN_USERNAME, password, None)


def main() -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            password = getpass('请输入 admin 密码：')
            if password != getpass('请再次输入密码：'):
                raise service.AuthError('两次输入的密码不一致。')
        create_admin(password)
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        raise SystemExit('请在支持隐藏输入的交互式终端运行此命令。') from None
    except service.AuthError as exc:
        raise SystemExit(str(exc)) from None
    print('admin 已创建。登录后可在个人资料中打开管理员空间。')


if __name__ == '__main__':
    main()
