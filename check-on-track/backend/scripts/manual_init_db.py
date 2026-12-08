# scripts/manual_init_db.py
import asyncio
import os
import sqlite3
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from app.core.database import Base  # 替换为你的实际Base类路径

# 配置数据库路径
DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_async_engine(DATABASE_URL, echo=True)

def sync_inspect_db(path: str = "instance/app.db"):
    """同步方式查看数据库状态"""
    try:
        conn = sqlite3.connect(path)
        cursor = conn.cursor()
        
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()
        
        print("\n🔍 同步检查结果:")
        print("-" * 40)
        if tables:
            for table in tables:
                print(f"表名: {table[0]}")
                cursor.execute(f"PRAGMA table_info({table[0]})")
                print("字段:", [col[1] for col in cursor.fetchall()])
        else:
            print("❌ 未检测到任何表")
        print("-" * 40)
        conn.close()
    except Exception as e:
        print(f"\n❌ 数据库检查失败: {str(e)}")

async def async_create_tables():
    """异步创建数据库表"""
    print("⏳ 正在初始化数据库...")
    try:
        # 关键修复点：使用独立事务块
        async with engine.begin() as conn:
            # 创建所有表
            await conn.run_sync(Base.metadata.create_all)
            print("\n✅ 数据库表创建提交完成")

            # 立即验证（使用新会话）
            async with AsyncSession(engine) as session:
                inspector = inspect(session.get_bind())
                tables = inspector.get_table_names()
                print(f"\n🔄 异步验证结果: {tables}")
                
    except Exception as e:
        print(f"\n🔥 数据库创建异常: {str(e)}")
        raise
    finally:
        print("\n🔍 执行最终状态检查...")
        await asyncio.to_thread(sync_inspect_db)
        await engine.dispose()

if __name__ == "__main__":
    import os
    os.makedirs("instance", exist_ok=True)
    
    try:
        asyncio.run(async_create_tables())
    except Exception as e:
        print(f"\n❌ 主程序异常: {str(e)}")
    finally:
        print("\n🏁 程序执行结束")