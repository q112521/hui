import pymysql
import os
import threading
import hashlib
import time
import re
from collections import OrderedDict
import unicodedata
import traceback

class DatabaseManager:
    """数据库管理器类，用于处理所有数据库操作"""
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(DatabaseManager, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance
    
    def __init__(self, config=None):
        """初始化数据库连接和相关配置"""
        self.conn = None
        self.cursor = None
        self.config = config or {}
        
        # 设置最大重试次数
        self.max_retries = self.config.get('max_retries', 3)
        
        # 连接数据库
        self.connect()
        
        # 创建/更新表结构
        self._create_tables()
    
    def connect(self):
        """连接到MySQL数据库"""
        try:
            # 如果已有连接，先尝试关闭
            if self.conn:
                try:
                    self.conn.close()
                except:
                    pass
                self.conn = None
                self.cursor = None
                
            # 创建新连接
            self.conn = pymysql.connect(
                host='116.62.132.252',
                user='newsoft',
                password='H3KFHN35h3ZY22Ef',
                database='newsoft',
                charset='utf8mb4',
                cursorclass=pymysql.cursors.Cursor,
                connect_timeout=10,
                read_timeout=30,
                write_timeout=30
            )
            self.cursor = self.conn.cursor()
            print("成功连接到MySQL数据库")
            
            # 立即测试连接
            self.cursor.execute("SELECT 1")
            result = self.cursor.fetchone()
            if not (result and result[0] == 1):
                raise pymysql.Error("数据库连接测试失败")
                
            return True
        except pymysql.Error as e:
            print(f"数据库连接错误: {e}")
            self.conn = None
            self.cursor = None
            return False
        except Exception as e:
            print(f"连接数据库时出现未知错误: {e}")
            self.conn = None
            self.cursor = None
            return False
    
    def _check_connection(self):
        """检查数据库连接是否正常"""
        try:
            if self.conn is None or self.cursor is None:
                print("数据库连接对象不存在，尝试重新连接")
                self.connect()
                return self.conn is not None and self.cursor is not None
                
            # 尝试执行一个简单的查询
            try:
                self.cursor.execute("SELECT 1")
                result = self.cursor.fetchone()
                # 检查结果是否正确
                return result is not None and result[0] == 1
            except (pymysql.Error, AttributeError, TypeError) as e:
                print(f"数据库连接测试失败: {e}")
                # 重新连接
                self.connect()
                return self.conn is not None and self.cursor is not None
        except Exception as e:
            print(f"检查数据库连接时出现未知错误: {e}")
            try:
                # 尝试重新连接
                self.connect()
                return self.conn is not None and self.cursor is not None
            except:
                return False
    
    def is_connected(self):
        """检查数据库连接是否正常，公共方法"""
        return self._check_connection()
    
    def _execute_with_retry(self, operation, *args, **kwargs):
        """执行SQL操作，如果连接断开则重试"""
        max_retries = self.max_retries
        retry_count = 0
        
        while retry_count < max_retries:
            try:
                # 确保连接有效
                if not self._check_connection():
                    retry_count += 1
                    print(f"数据库连接检查失败，重试 {retry_count}/{max_retries}")
                    time.sleep(1)
                    continue
                
                # 确保连接和游标都存在
                if self.conn is None or self.cursor is None:
                    print("连接或游标为空，尝试重新初始化")
                    self.connect()
                    if self.conn is None or self.cursor is None:
                        retry_count += 1
                        print(f"重新初始化连接失败，重试 {retry_count}/{max_retries}")
                        time.sleep(1)
                        continue
                
                # 执行操作
                try:
                    return operation(*args, **kwargs)
                except (pymysql.Error, AttributeError, TypeError) as e:
                    # 检查错误是否与'NoneType'有关
                    if "NoneType" in str(e) and "has no attribute" in str(e):
                        print(f"数据库对象为None: {e}，尝试重连")
                        self.conn = None
                        self.cursor = None
                        self.connect()
                        retry_count += 1
                        continue
                    else:
                        # 其他错误直接抛出
                        raise
            except (pymysql.Error, AttributeError, TypeError) as e:
                retry_count += 1
                print(f"数据库操作失败，重试 {retry_count}/{max_retries}: {e}")
                
                if retry_count >= max_retries:
                    raise
                
                # 尝试重新连接
                self.connect()
                time.sleep(1)
        
        raise pymysql.Error("达到最大重试次数，操作失败")
    
    def _create_tables(self):
        """创建必要的数据表"""
        try:
            if not self._check_connection():
                print("无法创建表：数据库连接失败")
                return
                
            # 创建身份证表
            self.cursor.execute('''
                CREATE TABLE IF NOT EXISTS id_cards (
                    id_number VARCHAR(50) PRIMARY KEY,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # 创建问题答案表 (jietu_liebiao)
            self.cursor.execute('''
                CREATE TABLE IF NOT EXISTS jietu_liebiao (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    md5 VARCHAR(32),
                    question TEXT,
                    answer TEXT,
                    image_path VARCHAR(255),
                    question_type VARCHAR(50) DEFAULT '选择题',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # 创建ID与问题关联表 - 不添加外键约束，添加answer字段
            # 不再删除id_text表，改为使用IF NOT EXISTS保留数据
            self.cursor.execute('''
                CREATE TABLE IF NOT EXISTS id_text (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    id_number VARCHAR(50),
                    question TEXT,
                    answer TEXT,
                    question_type VARCHAR(50) DEFAULT '选择题',
                    image_path VARCHAR(255),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX (id_number)
                )
            ''')
            
            # 检查必要的字段是否存在
            self._ensure_column_exists('jietu_liebiao', 'image_path', 'VARCHAR(255)')
            self._ensure_column_exists('jietu_liebiao', 'question_type', 'VARCHAR(50) DEFAULT "选择题"')
            self._ensure_column_exists('id_text', 'answer', 'TEXT')
            
            self.conn.commit()
            print("数据库表结构创建/更新完成")
        except pymysql.Error as e:
            print(f"创建表错误: {e}")
            try:
                self.conn.rollback()
            except:
                pass
    
 
    
    def _ensure_column_exists(self, table, column, column_type):
        """确保表中存在指定的列"""
        if not self._check_connection():
            print(f"无法检查字段 {column}：数据库连接失败")
            return
            
        try:
            self.cursor.execute(f"SHOW COLUMNS FROM {table} LIKE %s", (column,))
            if not self.cursor.fetchone():
                print(f"添加{column}字段到{table}表")
                self.cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")
                self.conn.commit()
        except pymysql.Error as e:
            print(f"检查或添加字段时出错: {e}")
    
    def add_id_card(self, id_number):
        """添加新的身份证号码"""
        def _add_id_card():
            # 显式设置created_at为当前时间戳
            self.cursor.execute("INSERT INTO id_cards (id_number, created_at) VALUES (%s, NOW())", (id_number,))
            self.conn.commit()
            return True
            
        try:
            return self._execute_with_retry(_add_id_card)
        except pymysql.IntegrityError:
            # 主键冲突，身份证号已存在
            return False
        except pymysql.Error as e:
            print(f"添加身份证号错误: {e}")
            return False
    
    def delete_id_card(self, id_number):
        """从表格中删除身份证号码和关联的题目数据"""
        def _delete_id_card():
            # 先删除id_text表中的关联记录
            self.cursor.execute("DELETE FROM id_text WHERE id_number = %s", (id_number,))
            deleted_questions = self.cursor.rowcount
            
            # 再删除id_cards表中的身份证号
            self.cursor.execute("DELETE FROM id_cards WHERE id_number = %s", (id_number,))
            deleted_id_card = self.cursor.rowcount
            
            self.conn.commit()
            print(f"已删除身份证号 {id_number}，同时删除了 {deleted_questions} 条相关题目")
            return True
            
        try:
            return self._execute_with_retry(_delete_id_card)
        except pymysql.Error as e:
            print(f"删除身份证号错误: {e}")
            try:
                self.conn.rollback()
            except:
                pass
            return False
    
    def get_all_id_cards(self):
        """获取所有身份证号码"""
        def _get_all_id_cards():
            # 先关闭现有连接，然后重新连接以确保获取最新数据
            try:
                if self.conn:
                    print("关闭现有数据库连接，准备获取最新身份证号码列表")
                    self.conn.close()
                    self.conn = None
                    self.cursor = None
            except Exception as e:
                print(f"关闭现有连接时出错: {e}")
            
            # 重新连接数据库
            self.connect()
            
            # 添加NOCACHE查询提示
            self.cursor.execute("SELECT SQL_NO_CACHE id_number FROM id_cards ORDER BY created_at DESC")
            result = [row[0] for row in self.cursor.fetchall()]
            print(f"已从数据库获取 {len(result)} 条身份证号码")
            return result
            
        try:
            return self._execute_with_retry(_get_all_id_cards)
        except pymysql.Error as e:
            print(f"获取身份证号错误: {e}")
            return []
    
    def check_id_card_exists(self, id_number):
        """检查身份证号是否存在"""
        def _check_id_card_exists():
            self.cursor.execute("SELECT COUNT(*) FROM id_cards WHERE id_number = %s", (id_number,))
            return self.cursor.fetchone()[0] > 0
            
        try:
            return self._execute_with_retry(_check_id_card_exists)
        except pymysql.Error as e:
            print(f"检查身份证号错误: {e}")
            return False
    
    def add_qa_pair(self, id_number, question, answer, image_path, question_type=None):
        """
        添加问题答案对
        
        参数:
            id_number: 身份证号码
            question: 问题文本
            answer: 答案文本
            image_path: 图片路径 (已禁用，不再保存到数据库)
            question_type: 问题类型，默认根据问题长度自动判断
        
        返回:
            int: 成功返回id_text表中的记录ID，失败返回None
        """
        try:
            # 防止注入
            question_text = question.strip() if question else ""
            answer_text = answer.strip() if answer else ""
            # 注释掉image_path处理，始终使用空字符串
            # image_path_text = image_path.strip() if image_path else ""
            image_path_text = ""  # 不再保存image_path到数据库
            
            # 如果问题类型为空，根据问题文本第一行的长度自动判断
            if question_type is None:
                lines = question_text.split('\n')
                first_line = lines[0].strip() if lines else question_text
                question_type = "选择题" if len(first_line) > 12 else "名词解释"
            
            def _add_qa_pair():
                # 确保身份证号存在
                if not self.check_id_card_exists(id_number):
                    self.add_id_card(id_number)
                
                # 使用函数外部定义的answer_text
                nonlocal answer_text
                
                # 1. 先查找jietu_liebiao表中是否存在相同的问题及答案
                self.cursor.execute(
                    "SELECT id, answer FROM jietu_liebiao WHERE question = %s",
                    (question_text,)
                )
                result = self.cursor.fetchone()
                
                # 2. 如果在jietu_liebiao表中找到答案，直接使用该答案
                if result and result[1] and result[1].strip():
                    jietu_id, existing_answer = result
                    print(f"在jietu_liebiao表中找到现有答案: '{existing_answer}'")
                    
                    # 使用现有答案更新answer_text
                    answer_text = existing_answer
                elif answer_text:
                    # 3. 如果有提供新答案但jietu_liebiao中没有找到题目，则保存到jietu_liebiao
                    print(f"将新答案保存到jietu_liebiao表中: '{answer_text}'")
                    
                    # 再次检查题目是否存在（可能存在但没有答案）
                    self.cursor.execute(
                        "SELECT id FROM jietu_liebiao WHERE question = %s",
                        (question_text,)
                    )
                    existing_record = self.cursor.fetchone()
                    
                    if existing_record:
                        # 如果题目已存在，更新答案
                        jietu_id = existing_record[0]
                        print(f"题目已存在于jietu_liebiao表(ID={jietu_id})，更新现有记录的答案")
                        self.cursor.execute(
                            # "UPDATE jietu_liebiao SET answer = %s, question_type = %s, image_path = %s WHERE id = %s",
                            # (answer_text, question_type, image_path_text, jietu_id)
                            "UPDATE jietu_liebiao SET answer = %s, question_type = %s WHERE id = %s",
                            (answer_text, question_type, jietu_id)
                        )
                    else:
                        # 如果题目不存在，插入新记录
                        print(f"题目不存在于jietu_liebiao表，插入新记录")
                        self.cursor.execute(
                            # "INSERT INTO jietu_liebiao (question, answer, image_path, question_type) VALUES (%s, %s, %s, %s)",
                            # (question_text, answer_text, image_path_text, question_type)
                            "INSERT INTO jietu_liebiao (question, answer, question_type) VALUES (%s, %s, %s)",
                            (question_text, answer_text, question_type)
                        )
                    
                    self.conn.commit()
                else:
                    # 没有答案且jietu_liebiao中也没找到答案
                    print(f"无答案的新题目，将只保存到id_text表中，不插入jietu_liebiao表")
                
                # 4. 始终将问题保存到id_text表中，使用最新的答案
                self.cursor.execute(
                    # "INSERT INTO id_text (id_number, question, answer, question_type, image_path) VALUES (%s, %s, %s, %s, %s)",
                    # (id_number, question_text, answer_text, question_type, image_path_text)
                    "INSERT INTO id_text (id_number, question, answer, question_type) VALUES (%s, %s, %s, %s)",
                    (id_number, question_text, answer_text, question_type)
                )
                self.conn.commit()
                
                # 返回新插入的id_text记录ID
                return self.cursor.lastrowid
            
            return self._execute_with_retry(_add_qa_pair)
        except pymysql.Error as e:
            print(f"添加问题答案对错误: {e}")
            try:
                self.conn.rollback()
            except:
                pass
            return None
    
    def get_qa_pairs_by_id(self, id_number):
        """获取指定身份证号的所有问题答案对"""
        def _get_qa_pairs_by_id():
            # 确保数据库连接有效，但不要每次都关闭再重新连接
            if not self._check_connection():
                print(f"[数据同步] 数据库连接不可用，尝试重新连接")
                self.connect()
            
            print(f"[数据同步] 准备获取身份证 {id_number} 的题目数据")
            
            # 从id_text表获取问题和答案，使用SQL_NO_CACHE确保不使用查询缓存
            self.cursor.execute(
                """
                SELECT SQL_NO_CACHE id, question, answer, question_type, image_path 
                FROM id_text 
                WHERE id_number = %s 
                ORDER BY created_at
                """,
                (id_number,)
            )
            id_text_records = self.cursor.fetchall()
            
            # 输出记录数量，方便调试
            record_count = len(id_text_records)
            print(f"[数据同步] 从数据库获取到身份证 {id_number} 的 {record_count} 条题目记录")
            
            # 构建结果列表
            result = []
            for id_text_id, question, answer, question_type, image_path in id_text_records:
                # 添加到结果列表
                result.append((id_text_id, question, answer or "", image_path))
            
            # 返回结果列表
            return result
            
        try:
            # 获取问题和答案列表
            result = self._execute_with_retry(_get_qa_pairs_by_id)
            
            # 如果没有问题，直接返回空列表
            if not result:
                print(f"[数据同步] 身份证 {id_number} 没有题目数据")
                return []
                
            return result
        except Exception as e:
            print(f"[数据同步] 获取身份证 {id_number} 的题目数据时出错: {e}")
            traceback.print_exc()
            return []
    
    def delete_qa_pair(self, id_text_id):
        """删除问题答案对（只从id_text表中删除）"""
        def _delete_qa_pair():
            # 只删除id_text表中的记录
            self.cursor.execute("DELETE FROM id_text WHERE id = %s", (id_text_id,))
            self.conn.commit()
            return True
            
        try:
            return self._execute_with_retry(_delete_qa_pair)
        except pymysql.Error as e:
            print(f"删除问题答案对错误: {e}")
            try:
                self.conn.rollback()
            except:
                pass
            return False
    
    def find_answer_by_question(self, question):
        """根据问题查找答案"""
        if not question:
            print("[索引日志] 输入问题为空，直接返回空答案")
            return ""
        
        # 去除空白字符
        question = question.strip()
        if not question:
            print("[索引日志] 去除空白后问题为空，直接返回空答案")
            return ""
        
        if not self._check_connection():
            print("[索引日志] 数据库连接失败，无法查找答案")
            return ""
        
        try:
            def _execute():
                import re
                
                print("\n" + "="*60)
                print(f"[索引日志] 开始查找问题答案: '{question}'")
                print(f"[索引日志] 问题字符数: {len(question)}")
                print("="*60)
                
                # 首先尝试通过完整问题直接查询
                try:
                    # 使用完整问题进行精确匹配
                    self.cursor.execute(
                        "SELECT id, answer FROM jietu_liebiao WHERE question = %s AND answer IS NOT NULL AND answer != ''",
                        (question,)
                    )
                    exact_match = self.cursor.fetchone()
                    if exact_match and exact_match[1] and exact_match[1].strip():
                        exact_id, exact_answer = exact_match
                        print(f"[索引日志] 通过完整问题精确匹配找到答案 (ID={exact_id})")
                        print(f"[索引日志] 精确匹配答案: '{exact_answer[:100]}{'...' if len(exact_answer)>100 else ''}'")
                        print("="*60 + "\n")
                        return exact_answer.strip()
                    else:
                        print(f"[索引日志] 完整问题精确匹配未找到结果，继续模糊匹配")
                except Exception as e:
                    print(f"[索引日志] 完整问题查询出错: {e}")
                
                # 重新启用正则匹配和模糊匹配代码
                # 获取问题的第一行
                lines = question.split('\n')
                first_line = lines[0].strip()
                print(f"[索引日志] 问题首行: '{first_line}'")
                print(f"[索引日志] 首行字符数: {len(first_line)}")
                
                # 判断题目类型
                question_type = "名词解释" if len(first_line) < 16 else "选择题"
                print(f"[索引日志] 根据长度判断题目类型为: {question_type}")
                
                # 准备匹配文本
                matching_text = ""
                
                # 根据题目类型准备匹配文本
                if question_type == "名词解释":
                    # 少于16个字符：使用完整第一行
                    matching_text = first_line
                    print(f"[索引日志] 名词解释类型，使用完整首行匹配: '{matching_text}'")
                else:
                    # 大于等于16个字符：使用前16个字符
                    matching_text = first_line[:16]
                    print(f"[索引日志] 选择题类型，使用前16字符匹配: '{matching_text}'")
                
                # 检查是否有汉字
                has_chinese = any('\u4e00' <= char <= '\u9fff' for char in first_line)
                chinese_chars = ''.join(char for char in first_line if '\u4e00' <= char <= '\u9fff')
                print(f"[索引日志] 首行包含汉字: {has_chinese}, 汉字数量: {len(chinese_chars)}, 汉字: '{chinese_chars}'")
                
                # 为正则表达式准备参数
                regex_pattern = ""
                if has_chinese:
                    print(f"[索引日志] 检测到包含汉字的问题")
                    # 提取汉字部分
                    chinese_only = ''.join(char for char in matching_text if '\u4e00' <= char <= '\u9fff')
                    if chinese_only and len(chinese_only) >= 2:
                        original_text = matching_text
                        # 用正则表达式转换：保留所有汉字，其他字符替换为 .*
                        regex_pattern = ''
                        for char in original_text:
                            if '\u4e00' <= char <= '\u9fff':
                                regex_pattern += char
                            else:
                                regex_pattern += '.*'
                        # 移除连续的 .*
                        regex_pattern = re.sub(r'(\.\*)+', '.*', regex_pattern)
                        print(f"[索引日志] 使用正则表达式匹配，原文本: '{original_text}' -> 正则模式: '{regex_pattern}'")
                else:
                    # 非汉字问题，构造正则表达式
                    regex_pattern = matching_text
                    # 转义正则表达式特殊字符
                    regex_pattern = re.escape(regex_pattern)
                    print(f"[索引日志] 使用普通文本正则匹配: '{regex_pattern}'")
                
                # 在jietu_liebiao表中查找匹配
                try:
                    # 检查jietu_liebiao表中的总记录数
                    try:
                        self.cursor.execute("SELECT COUNT(*) FROM jietu_liebiao")
                        total_records = self.cursor.fetchone()[0]
                        print(f"[索引日志] jietu_liebiao表总记录数: {total_records}")
                        
                        # 检查带答案的记录数
                        self.cursor.execute("SELECT COUNT(*) FROM jietu_liebiao WHERE answer IS NOT NULL AND answer != ''")
                        answered_records = self.cursor.fetchone()[0]
                        print(f"[索引日志] jietu_liebiao表中带答案的记录数: {answered_records}")
                    except Exception as e:
                        print(f"[索引日志] 获取表统计信息时出错: {e}")
                    
                    # 使用正则表达式查询
                    sql = """
                    SELECT id, question, answer FROM jietu_liebiao 
                    WHERE question REGEXP %s AND answer IS NOT NULL AND answer != '' 
                    ORDER BY id DESC LIMIT 3
                    """
                    print(f"[索引日志] 执行正则匹配SQL: {sql}")
                    print(f"[索引日志] 正则匹配参数: '{regex_pattern}'")
                    
                    self.cursor.execute(sql, (regex_pattern,))
                    all_results = self.cursor.fetchall()
                    
                    if all_results:
                        print(f"[索引日志] 正则匹配找到{len(all_results)}条结果:")
                        for idx, result_row in enumerate(all_results):
                            row_id, row_question, row_answer = result_row
                            # 仅显示问题的前100个字符和答案的前100个字符
                            print(f"[索引日志] 结果{idx+1}: ID={row_id}, 问题='{row_question[:100]}{'...' if len(row_question)>100 else ''}', 答案='{row_answer[:100]}{'...' if len(row_answer)>100 else ''}'")
                        
                        if all_results[0][2] and all_results[0][2].strip():
                            answer = all_results[0][2].strip()
                            print(f"[索引日志] 使用第一个正则匹配结果作为答案: '{answer}'")
                            print("[索引日志] 已在数据库找到答案，不需要保存题目到jietu_liebiao表")
                            print("="*60 + "\n")
                            return answer
                    else:
                        print(f"[索引日志] 未找到正则匹配结果")
                        
                        # 如果正则匹配失败，尝试回退到LIKE模糊匹配
                        like_param = f"%{matching_text}%"
                        sql = """
                        SELECT id, question, answer FROM jietu_liebiao 
                        WHERE question LIKE %s AND answer IS NOT NULL AND answer != '' 
                        ORDER BY id DESC LIMIT 3
                        """
                        print(f"[索引日志] 正则匹配失败，执行LIKE模糊匹配SQL: {sql}")
                        print(f"[索引日志] 模糊匹配参数: '{like_param}'")
                        
                        self.cursor.execute(sql, (like_param,))
                        like_results = self.cursor.fetchall()
                        
                        if like_results:
                            print(f"[索引日志] LIKE模糊匹配找到{len(like_results)}条结果:")
                            for idx, result_row in enumerate(like_results):
                                row_id, row_question, row_answer = result_row
                                print(f"[索引日志] 结果{idx+1}: ID={row_id}, 问题='{row_question[:100]}{'...' if len(row_question)>100 else ''}', 答案='{row_answer[:100]}{'...' if len(row_answer)>100 else ''}'")
                            
                            if like_results[0][2] and like_results[0][2].strip():
                                answer = like_results[0][2].strip()
                                print(f"[索引日志] 使用第一个LIKE模糊匹配结果作为答案: '{answer}'")
                                print("[索引日志] 已在数据库找到答案，不需要保存题目到jietu_liebiao表")
                                print("="*60 + "\n")
                                return answer
                        else:
                            print(f"[索引日志] LIKE模糊匹配也未找到结果")
                
                except Exception as e:
                    print(f"[索引日志] 查询数据库时出错: {e}")
                    traceback.print_exc()
                
                # 移除此处对jietu_liebiao表的保存操作，仅在API找到答案后才需要保存
                print("[索引日志] 在jietu_liebiao表中未找到答案，将由API查询")
                print("[索引日志] 查找答案过程结束，未找到匹配答案")
                print("="*60 + "\n")
                return ""
            
            # 使用带重试的执行器
            return self._execute_with_retry(_execute)
            
        except pymysql.Error as e:
            print(f"[索引日志] 查找答案时发生数据库错误: {e}")
            return ""
        except Exception as e:
            print(f"[索引日志] 查找答案时发生未知错误: {e}")
            traceback.print_exc()
            return ""
    
    def clear_qa_pairs_by_id(self, id_number):
        """清除指定身份证号的所有问题答案关联（只删除id_text表中的数据）"""
        def _clear_qa_pairs_by_id():
            # 删除id_text表中的关联记录
            self.cursor.execute(
                "DELETE FROM id_text WHERE id_number = %s",
                (id_number,)
            )
            self.conn.commit()
            return True
            
        try:
            return self._execute_with_retry(_clear_qa_pairs_by_id)
        except pymysql.Error as e:
            print(f"清除问题答案关联错误: {e}")
            try:
                self.conn.rollback()
            except:
                pass
            return False
    
    def update_image_path(self, id_text_id, image_path):
        """更新问题答案对的图片路径
        
        注意：此功能已禁用，不再保存image_path到数据库
        
        Args:
            id_text_id: id_text表中的记录ID
            image_path: 新的图片路径（通常是FTP URL）
            
        Returns:
            始终返回True以避免影响程序流程
        """
        # 此功能已禁用，不再保存image_path到数据库
        print(f"[已禁用] 保存图片路径功能已禁用，不再将image_path保存到数据库: id={id_text_id}, path={image_path}")
        return True
        
        # 以下代码已禁用
        """
        def _update_image_path():
            self.cursor.execute(
                "UPDATE id_text SET image_path = %s WHERE id = %s",
                (image_path, id_text_id)
            )
            self.conn.commit()
            print(f"已更新问题 {id_text_id} 的图片路径: {image_path}")
            return True
            
        try:
            return self._execute_with_retry(_update_image_path)
        except pymysql.Error as e:
            print(f"更新图片路径错误: {e}")
            return False
        """
    
    def update_qa_answer(self, id_text_id, answer, from_api=False):
        """更新问题答案对的答案
        
        Args:
            id_text_id: id_text表中的记录ID
            answer: 新的答案
            from_api: 是否来自API查询结果，默认为False
            
        Returns:
            成功返回True，失败返回False
        """
        # 检查参数
        if id_text_id is None:
            print("更新答案错误: id_text_id不能为None")
            return False
            
        def _update_qa_answer():
            # 确保连接有效
            if self.conn is None or self.cursor is None:
                raise pymysql.Error("数据库连接无效")
                
            print(f"\n" + "="*60)
            print(f"[数据库日志] 开始更新答案: id_text_id={id_text_id}, from_api={from_api}")
            print(f"[数据库日志] 新答案内容: '{answer[:100]}{'...' if len(answer) > 100 else ''}'")
            
            # 获取问题，用于在jietu_liebiao表中更新
            self.cursor.execute(
                "SELECT question, question_type FROM id_text WHERE id = %s",
                (id_text_id,)
            )
            result = self.cursor.fetchone()
            
            if not result or not result[0]:
                print(f"[数据库日志] 错误: 未找到ID为{id_text_id}的问题")
                return False
                
            question = result[0]
            question_type = result[1] if len(result) > 1 and result[1] else ("选择题" if len(question) > 16 else "名词解释")
            
            print(f"[数据库日志] 找到问题: '{question[:100]}{'...' if len(question) > 100 else ''}'")
            print(f"[数据库日志] 问题类型: {question_type}")
            
            # 添加一个变量记录是否需要更新数据库
            needs_update = True
            
            # 检查答案是否已经是相同的
            self.cursor.execute("SELECT answer FROM id_text WHERE id = %s", (id_text_id,))
            current_answer_result = self.cursor.fetchone()
            if current_answer_result and current_answer_result[0] == answer:
                print(f"[数据库日志] id_text表中答案已经是最新的，无需更新")
                needs_update = False
            
            # 如果需要更新，则更新id_text表
            rows_affected = 0
            if needs_update:
                try:
                    update_id_text_sql = "UPDATE id_text SET answer = %s WHERE id = %s"
                    self.cursor.execute(update_id_text_sql, (answer, id_text_id))
                    rows_affected = self.cursor.rowcount
                    print(f"[数据库日志] 更新id_text表: SQL={update_id_text_sql}")
                    print(f"[数据库日志] 参数: answer='{answer[:50]}...'(截断显示), id_text_id={id_text_id}")
                    print(f"[数据库日志] id_text表更新结果: 影响行数={rows_affected}")
                    
                    if rows_affected == 0:
                        print(f"[数据库日志] 警告: id_text表中没有记录被更新，可能ID不存在: {id_text_id}")
                except Exception as e:
                    print(f"[数据库日志] 更新id_text表出错: {e}")
                    traceback.print_exc()
                    try:
                        self.conn.rollback()
                    except:
                        pass
                    return False
            
            # 如果答案不是来自API，则不更新jietu_liebiao表
            if not from_api:
                print(f"[数据库日志] 答案不是来自API，跳过jietu_liebiao表的更新")
                self.conn.commit()
                print(f"[数据库日志] 事务提交成功，仅更新了id_text表")
                return True
            
            # 只有API找到的答案才进行下面的操作
            print(f"[数据库日志] 答案来自API，继续处理jietu_liebiao表")
            
            # 2. 检查jietu_liebiao表中是否已存在该问题
            check_sql = "SELECT id, answer FROM jietu_liebiao WHERE question = %s"
            self.cursor.execute(check_sql, (question,))
            print(f"[数据库日志] 检查jietu_liebiao表: SQL={check_sql}")
            print(f"[数据库日志] 参数: question='{question[:50]}...'(截断显示)")
            
            jietu_result = self.cursor.fetchone()
            
            # 如果在jietu_liebiao表中找到记录，更新答案
            if jietu_result:
                jietu_id, jietu_answer = jietu_result
                print(f"[数据库日志] 在jietu_liebiao表中找到匹配记录: ID={jietu_id}")
                print(f"[数据库日志] 当前答案: '{jietu_answer}'")
                
                # 检查答案是否相同，避免重复更新
                if jietu_answer != answer:
                    update_jietu_sql = "UPDATE jietu_liebiao SET answer = %s WHERE id = %s"
                    self.cursor.execute(update_jietu_sql, (answer, jietu_id))
                    jietu_rows = self.cursor.rowcount
                    print(f"[数据库日志] 更新jietu_liebiao表: SQL={update_jietu_sql}")
                    print(f"[数据库日志] 参数: answer='{answer[:50]}...'(截断显示), jietu_id={jietu_id}")
                    print(f"[数据库日志] jietu_liebiao表更新结果: 影响行数={jietu_rows}")
                else:
                    print(f"[数据库日志] jietu_liebiao表中答案已经是最新的，无需更新")
            else:
                # 如果在jietu_liebiao表中没有找到记录，插入新记录
                print(f"[数据库日志] 问题在jietu_liebiao表中不存在，插入新记录: SQL=INSERT INTO jietu_liebiao (question, answer, question_type) VALUES (%s, %s, %s)")
                print(f"[数据库日志] 参数: question='{question[:50]}...'(截断显示), answer='{answer[:50]}...'(截断显示), question_type={question_type}")
                self.cursor.execute(
                    "INSERT INTO jietu_liebiao (question, answer, question_type) VALUES (%s, %s, %s)",
                    (question, answer, question_type)
                )
                new_jietu_id = self.cursor.lastrowid
                print(f"[数据库日志] 插入结果: 新ID={new_jietu_id}")
            
            # 提交事务
            self.conn.commit()
            print(f"[数据库日志] 事务提交成功，已更新两个表中的答案")
            return True
        
        try:
            return self._execute_with_retry(_update_qa_answer)
        except Exception as e:
            print(f"[数据库日志] 更新答案时出错: {e}")
            traceback.print_exc()
            return False
    
    def update_id_text_question(self, id_text_id, question):
        """更新问题答案对的问题内容
        
        Args:
            id_text_id: id_text表中的记录ID
            question: 新的问题内容
            
        Returns:
            成功返回True，失败返回False
        """
        # 检查参数
        if id_text_id is None:
            print("更新问题错误: id_text_id不能为None")
            return False
            
        def _update_id_text_question():
            # 确保连接有效
            if self.conn is None or self.cursor is None:
                raise pymysql.Error("数据库连接无效")
                
            print(f"\n" + "="*60)
            print(f"[数据库日志] 开始更新问题: id_text_id={id_text_id}")
            print(f"[数据库日志] 新问题内容: '{question[:100]}{'...' if len(question) > 100 else ''}'")
            
            # 获取当前问题和答案，用于更新或处理jietu_liebiao表
            self.cursor.execute(
                "SELECT question, answer, question_type FROM id_text WHERE id = %s",
                (id_text_id,)
            )
            result = self.cursor.fetchone()
            
            if not result:
                print(f"[数据库日志] 错误: 未找到ID为{id_text_id}的问题")
                return False
                
            old_question = result[0]
            answer = result[1] or ""
            question_type = result[2] if len(result) > 2 and result[2] else ("选择题" if len(question) > 16 else "名词解释")
            
            print(f"[数据库日志] 找到旧问题: '{old_question[:100]}{'...' if len(old_question) > 100 else ''}'")
            print(f"[数据库日志] 当前答案: '{answer[:100]}{'...' if len(answer) > 100 else ''}'")
            print(f"[数据库日志] 问题类型: {question_type}")
            
            # 添加一个变量记录是否需要更新数据库
            needs_update = True
            
            # 检查问题是否已经是相同的
            if old_question == question:
                print(f"[数据库日志] id_text表中问题已经是最新的，无需更新")
                needs_update = False
            
            # 如果需要更新，则更新id_text表
            rows_affected = 0
            if needs_update:
                try:
                    # 根据文本长度重新判断问题类型
                    lines = question.split('\n')
                    first_line = lines[0].strip() if lines else question
                    new_question_type = "名词解释" if len(first_line) <= 16 else "选择题"
                    
                    update_id_text_sql = "UPDATE id_text SET question = %s, question_type = %s WHERE id = %s"
                    self.cursor.execute(update_id_text_sql, (question, new_question_type, id_text_id))
                    rows_affected = self.cursor.rowcount
                    print(f"[数据库日志] 更新id_text表: SQL={update_id_text_sql}")
                    print(f"[数据库日志] 参数: question='{question[:50]}...'(截断显示), question_type={new_question_type}, id_text_id={id_text_id}")
                    print(f"[数据库日志] id_text表更新结果: 影响行数={rows_affected}")
                    
                    if rows_affected == 0:
                        print(f"[数据库日志] 警告: id_text表中没有记录被更新，可能ID不存在: {id_text_id}")
                except Exception as e:
                    print(f"[数据库日志] 更新id_text表出错: {e}")
                    traceback.print_exc()
                    try:
                        self.conn.rollback()
                    except:
                        pass
                    return False
            
            # 无论答案是否为空，都检查并更新jietu_liebiao表中的题目内容
            try:
                # 先检查jietu_liebiao表中是否存在旧问题
                check_sql = "SELECT id, answer FROM jietu_liebiao WHERE question = %s"
                self.cursor.execute(check_sql, (old_question,))
                print(f"[数据库日志] 检查jietu_liebiao表中是否存在旧问题: SQL={check_sql}")
                print(f"[数据库日志] 参数: question='{old_question[:50]}...'(截断显示)")
                
                jietu_result = self.cursor.fetchone()
                
                # 如果在jietu_liebiao表中找到记录，更新问题
                if jietu_result:
                    jietu_id = jietu_result[0]
                    jietu_answer = jietu_result[1] if len(jietu_result) > 1 else ""
                    print(f"[数据库日志] 在jietu_liebiao表中找到匹配记录: ID={jietu_id}")
                    
                    # 更新jietu_liebiao表中的问题内容
                    update_jietu_sql = "UPDATE jietu_liebiao SET question = %s, question_type = %s WHERE id = %s"
                    self.cursor.execute(update_jietu_sql, (question, new_question_type, jietu_id))
                    jietu_rows = self.cursor.rowcount
                    print(f"[数据库日志] 更新jietu_liebiao表: SQL={update_jietu_sql}")
                    print(f"[数据库日志] 参数: question='{question[:50]}...'(截断显示), question_type={new_question_type}, jietu_id={jietu_id}")
                    print(f"[数据库日志] jietu_liebiao表更新结果: 影响行数={jietu_rows}")
                else:
                    # 如果jietu_liebiao中不存在，但有答案，则插入新记录
                    if answer.strip():
                        print(f"[数据库日志] 问题在jietu_liebiao表中不存在但有答案，插入新记录")
                        insert_jietu_sql = "INSERT INTO jietu_liebiao (question, answer, question_type) VALUES (%s, %s, %s)"
                        self.cursor.execute(insert_jietu_sql, (question, answer, new_question_type))
                        new_jietu_id = self.cursor.lastrowid
                        print(f"[数据库日志] 插入jietu_liebiao表: SQL={insert_jietu_sql}")
                        print(f"[数据库日志] 参数: question='{question[:50]}...'(截断显示), answer='{answer[:50]}...'(截断显示), question_type={new_question_type}")
                        print(f"[数据库日志] 插入结果: 新ID={new_jietu_id}")
                    else:
                        print(f"[数据库日志] 旧问题在jietu_liebiao表中不存在且答案为空，无需添加到jietu_liebiao表")
            except Exception as e:
                print(f"[数据库日志] 处理jietu_liebiao表时出错: {e}")
                traceback.print_exc()
                # 这里不返回False，因为主要更新的是id_text表
            
            # 提交事务
            self.conn.commit()
            print(f"[数据库日志] 事务提交成功，问题内容已更新")
            return True
        
        try:
            return self._execute_with_retry(_update_id_text_question)
        except Exception as e:
            print(f"[数据库日志] 更新问题时出错: {e}")
            traceback.print_exc()
            return False
    
    def update_id_text_answer(self, id_text_id, answer):
        """更新问题答案对的答案内容，内部调用update_qa_answer实现
        
        Args:
            id_text_id: id_text表中的记录ID
            answer: 新的答案内容
            
        Returns:
            成功返回True，失败返回False
        """
        print(f"[数据库日志] 调用update_id_text_answer方法，将转发到update_qa_answer方法")
        # 直接调用update_qa_answer实现功能，并设置from_api=True确保更新jietu_liebiao表
        return self.update_qa_answer(id_text_id, answer, from_api=True)
    
    def get_api_questions_by_id(self, id_number):
        """获取特定身份证下通过API获取答案的题目
        
        这个方法查询那些答案来源于API的题目（即同时在id_text和jietu_liebiao表中存在的题目）
        
        Args:
            id_number: 身份证号码
            
        Returns:
            list: 包含(id_text_id, question, answer)元组的列表
        """
        def _get_api_questions_by_id():
            # 确保连接有效
            if self.conn is None or self.cursor is None:
                raise pymysql.Error("数据库连接无效")
                
            print(f"[数据库日志] 开始查询身份证 {id_number} 下通过API获取答案的题目")
            
            # 查询既存在于id_text表，又存在于jietu_liebiao表的题目
            # 这些题目很可能是通过API获取答案的
            query = """
                SELECT t.id, t.question, t.answer 
                FROM id_text t
                JOIN jietu_liebiao j ON t.question = j.question
                WHERE t.id_number = %s AND t.answer IS NOT NULL AND t.answer != ''
                ORDER BY t.id
            """
            
            self.cursor.execute(query, (id_number,))
            results = self.cursor.fetchall()
            
            print(f"[数据库日志] 查询结果: 找到 {len(results)} 个通过API获取答案的题目")
            
            # 返回题目列表，每个元素是(id_text_id, question, answer)
            return results
            
        try:
            return self._execute_with_retry(_get_api_questions_by_id)
        except Exception as e:
            print(f"获取API题目时出错: {str(e)}")
            traceback.print_exc()
            return []
    
    def __del__(self):
        """关闭数据库连接"""
        if self.conn:
            try:
                self.conn.close()
            except:
                pass 