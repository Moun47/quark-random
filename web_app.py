#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from flask import Flask, render_template, jsonify, request, session
from flask_cors import CORS
import requests
import random
from urllib.parse import quote, unquote
import os
import sys
import json

# 创建Flask应用实例
app = Flask(__name__)
# 启用CORS支持
CORS(app)

# 配置信息（直接写进程序中）
CONFIG = {
    "alist_host": "http://localhost:5244",
    "alist_username": "admin",
    "alist_password": "moun",
    "alist_mount_path": "/quark",
    "default_target_folder": "/quark/Random"
}

class AListRandomPlayer:
    def __init__(self, config=None):
        # 加载配置
        self.config = CONFIG if config is None else config
        self.session = requests.Session()
        self.token = None
        self.all_videos = []  # 存储视频文件
        self.current_folder = None  # 跟踪当前使用的文件夹路径
        
    def get_default_config(self):
        """获取默认配置"""
        return CONFIG.copy()
        
    def get_config_for_api(self):
        """获取配置用于API返回（隐藏密码）"""
        config = self.config.copy()
        if 'alist_password' in config:
            config['alist_password'] = ''
        return config
    
    def _ensure_url_protocol(self, url):
        """确保URL包含协议前缀"""
        if not url.startswith(('http://', 'https://')):
            return f'http://{url}'
        return url
        
    def login(self):
        """登录AList获取认证令牌"""
        print("正在登录AList...")
        
        alist_host = self._ensure_url_protocol(self.config['alist_host'])
        login_url = f"{alist_host}/api/auth/login"
        login_data = {
            "username": self.config['alist_username'],
            "password": self.config['alist_password']
        }
        
        try:
            response = self.session.post(login_url, json=login_data)
            response.raise_for_status()
            data = response.json()
            
            if data.get("code") == 200:
                self.token = data.get("data", {}).get("token")
                print("登录成功!")
                return True
            else:
                print(f"登录失败: {data.get('message', '未知错误')}")
                return False
        except requests.exceptions.RequestException as e:
            print(f"登录请求异常: {e}")
            return False
    
    def get_files(self, path):
        """获取指定路径下的文件列表"""
        print(f"正在获取{path}下的文件列表...")
        if not self.token:
            print("未登录，无法获取文件列表")
            return []
        
        alist_host = self._ensure_url_protocol(self.config['alist_host'])
        list_url = f"{alist_host}/api/fs/list"
        headers = {
            "Authorization": self.token
        }
        params = {
            "path": path,
            "password": "",
            "page": 1,
            "per_page": 200,  # 增加每页数量
            "refresh": True
        }
        
        try:
            # AList API /api/fs/list 需要 POST 请求才能正确处理 refresh 参数
            response = self.session.post(list_url, headers=headers, json=params)
            response.raise_for_status()
            
            data = response.json()
            
            if data.get("code") == 200:
                # 安全处理content字段
                content = data.get("data", {})
                files = content.get("content", []) if content.get("content") is not None else []
                print(f"成功获取到{len(files)}个条目（文件或文件夹）")
                return files
            else:
                print(f"获取文件列表失败: {data.get('message', '未知错误')}")
                return []
        except requests.exceptions.RequestException as e:
            print(f"获取文件列表请求异常: {e}")
            return []
        except Exception as e:
            print(f"处理文件列表时发生异常: {e}")
            return []
    
    def filter_video_files(self, files):
        """过滤出视频文件"""
        # 扩展视频文件扩展名列表
        video_extensions = {
            ".mp4", ".avi", ".mkv", ".wmv", ".mov", ".flv", ".webm", ".rmvb", ".m4v",
            ".mpg", ".mpeg", ".m2v", ".m4v", ".ts", ".m2ts", ".vob", ".divx", ".xvid",
            ".3gp", ".3g2", ".ogv", ".mxf", ".rm", ".asf", ".swf", ".f4v", ".iso"
        }
        
        video_files = []
        for f in files:
            if not f.get("is_dir", False):
                file_name = f.get("name", "")
                if any(file_name.lower().endswith(ext) for ext in video_extensions):
                    video_files.append(f)
        
        return video_files
    
    def get_video_play_url(self, file_path, request_host=None):
        """获取视频文件的播放链接（优先使用AList预览链接）"""
        # 如果提供了request_host，使用它来替换localhost
        if request_host:
            alist_host = self.config['alist_host'].replace('localhost', request_host)
        else:
            alist_host = self._ensure_url_protocol(self.config['alist_host'])
        
        if not self.token:
            print("未登录，无法获取播放链接")
            return None
        
        # 清理文件路径，确保格式正确
        clean_file_path = file_path.lstrip('/')
        clean_file_path = f"/{clean_file_path}" if clean_file_path else "/"
        clean_file_path = clean_file_path.replace('//', '/')  # 确保路径中没有双斜杠
        
        # 记录文件路径和token信息（用于调试）
        print(f"\n开始获取视频播放链接...")
        print(f"原始文件路径: {file_path}")
        print(f"清理后文件路径: {clean_file_path}")
        print(f"Token: {'存在' if self.token else '不存在'}")
        
        # 方法1：带sign参数的预览链接（与AList网页版完全相同，优先使用）
        try:
            print("尝试方法1：生成带sign预览链接（与AList网页版相同）...")
            sign_url = self.get_preview_link_with_sign(clean_file_path, request_host)
            if sign_url:
                print(f"成功生成带sign预览链接: {sign_url}")
                return sign_url
            else:
                print("警告：未获取到带sign的预览链接")
        except Exception as e:
            print(f"错误：获取带sign预览链接时发生异常: {e}")
            print(f"异常类型: {type(e).__name__}")
        
        # 方法2：普通预览链接（与AList网页版相同的/p/路径）
        try:
            print("尝试方法2：生成普通预览链接（与AList网页版相同）...")
            preview_url = f"{alist_host}/p{quote(clean_file_path)}"
            print(f"成功生成普通预览链接: {preview_url}")
            return preview_url
        except Exception as e:
            print(f"错误：获取普通预览链接时发生异常: {e}")
            print(f"异常类型: {type(e).__name__}")
        
        # 方法3：直接下载链接（备选方案）
        try:
            print("尝试方法3：生成直接下载链接（备选方案）...")
            direct_download_url = f"{alist_host}/d{quote(clean_file_path)}?auth={self.token}"
            print(f"成功生成直接下载链接: {direct_download_url}")
            return direct_download_url
        except Exception as e:
            print(f"错误：获取直接下载链接时发生异常: {e}")
            print(f"异常类型: {type(e).__name__}")
        
        print("严重错误：所有链接生成方法都失败了")
        return None
    
    def get_preview_link_with_sign(self, file_path, request_host=None):
        """获取带sign参数的预览链接（与AList网页版相同格式）"""
        if not self.token:
            return None
        
        # 如果提供了request_host，使用它来替换localhost
        if request_host:
            alist_host = self.config['alist_host'].replace('localhost', request_host)
        else:
            alist_host = self._ensure_url_protocol(self.config['alist_host'])
        
        try:
            # 获取文件所在目录的内容
            parent_path = file_path.rsplit('/', 1)[0] if '/' in file_path else '/'
            parent_path = parent_path.lstrip('/')
            parent_path = f"/{parent_path}" if parent_path else "/"
            parent_path = parent_path.replace('//', '/')  # 确保路径中没有双斜杠
            
            files = self.get_files(parent_path)
            
            if files:
                target_file = file_path.rsplit('/', 1)[-1]
                for f in files:
                    if f.get("name") == target_file and f.get("sign"):
                        preview_sign_url = f"{alist_host}/p{quote(file_path)}?sign={f['sign']}"
                        return preview_sign_url
            
            return None
        except Exception as e:
            print(f"获取带sign预览链接时发生错误: {e}")
            return None
    
    def get_all_videos_recursive(self, folder_path):
        """递归获取文件夹及其子文件夹中的所有视频文件"""
        all_videos = []
        
        def traverse(folder):
            # 清理路径，确保以单斜杠开头
            clean_folder = folder.lstrip('/')
            clean_folder = f"/{clean_folder}" if clean_folder else "/"
            
            # 获取当前文件夹内容
            contents = self.get_files(clean_folder)
            if not contents:
                return
            
            # 筛选当前文件夹中的视频文件
            videos = self.filter_video_files(contents)
            
            # 为每个视频文件添加完整路径
            for video in videos:
                video['full_path'] = f"{clean_folder}/{video.get('name')}"
                video['full_path'] = video['full_path'].replace('//', '/')  # 确保路径中没有双斜杠
                all_videos.append(video)
                
            print(f"在 {clean_folder} 中找到 {len(videos)} 个视频文件")
            
            # 递归遍历子文件夹
            for item in contents:
                if item.get("is_dir", False) and item.get("name"):
                    subfolder_path = f"{clean_folder}/{item['name']}"
                    subfolder_path = subfolder_path.replace('//', '/')  # 确保路径中没有双斜杠
                    print(f"正在进入子文件夹: {subfolder_path}")
                    traverse(subfolder_path)
        
        traverse(folder_path)
        return all_videos
    
    def get_random_video(self, folder_path=None, force_rescan=False, request_host=None):
        """获取一个随机视频文件"""
        # 如果未指定文件夹，使用配置中的默认文件夹
        if folder_path is None:
            folder_path = self.config['default_target_folder']
        
        # 每次访问服务页面时扫描一遍文件夹
        print(f"扫描{folder_path}及其子文件夹中的视频文件...")
        self.all_videos = self.get_all_videos_recursive(folder_path)
        self.current_folder = folder_path
        
        # 检查是否有视频列表
        if not self.all_videos:
            print("没有找到任何视频文件")
            return {
                "name": None,
                "path": None,
                "url": None,
                "total_videos": 0
            }
        
        # 随机选择一个视频文件
        selected_video = random.choice(self.all_videos)
        video_name = selected_video.get("name", "未知视频")
        video_path = selected_video.get("full_path", f"{folder_path}/{selected_video.get('name')}")
        
        print(f"随机选择的视频: {video_name}")
        print(f"视频完整路径: {video_path}")
        
        # 获取播放链接
        play_url = self.get_video_play_url(video_path, request_host)
        
        return {
            "name": video_name,
            "path": video_path,
            "url": play_url,
            "total_videos": len(self.all_videos)
        }
    

    
    def rescan_videos(self, folder_path=None):
        """重新扫描指定文件夹中的视频文件"""
        # 如果未指定文件夹，使用配置中的默认文件夹
        if folder_path is None:
            folder_path = self.config['default_target_folder']
            
        print(f"开始重新扫描{folder_path}及其子文件夹中的视频文件...")
        self.all_videos = self.get_all_videos_recursive(folder_path)
        self.current_folder = folder_path  # 更新当前文件夹
        
        return self.all_videos
    
    def load_videos_from_cache(self, folder_path):
        """从缓存加载指定文件夹的视频列表（仅当缓存与目标文件夹一致时）"""
        if self.current_folder == folder_path and self.all_videos:
            print(f"从缓存加载 {folder_path} 的视频列表，共 {len(self.all_videos)} 个视频")
            return True
        print(f"缓存不可用或文件夹不匹配，当前缓存文件夹: {self.current_folder}, 请求文件夹: {folder_path}")
        return False
    
    def get_folders(self, path="/"):
        """获取指定路径下的文件夹列表"""
        print(f"正在获取{path}下的文件夹列表...")
        if not self.token:
            print("未登录，无法获取文件夹列表")
            return []
        
        files = self.get_files(path)
        # 过滤出文件夹
        folders = [item for item in files if item.get("is_dir", False)]
        print(f"在{path}下找到{len(folders)}个文件夹")
        return folders

# 创建全局播放器实例
player = AListRandomPlayer()

@app.route('/')
def home():
    """主页面路由"""
    return render_template('index.html')

@app.route('/api/random-video')
def get_random_video():
    """获取随机视频的API接口"""
    # 获取请求参数中的文件夹路径，Flask会自动处理URL解码
    folder = request.args.get('folder', player.config['default_target_folder'])
    # 获取是否强制重新扫描的参数，默认为False
    force_rescan = request.args.get('force_rescan', 'false').lower() == 'true'
    # 获取请求的host，用于生成正确的视频URL
    request_host = request.host.split(':')[0] if ':' in request.host else request.host
    
    # 确保已登录
    if not player.token and not player.login():
        return jsonify({"error": "AList登录失败"}), 500
    
    # 获取随机视频，传递force_rescan参数和request_host
    video = player.get_random_video(folder, force_rescan, request_host)
    if not video:
        return jsonify({"error": "没有找到视频文件"}), 404
    
    return jsonify(video)

@app.route('/api/rescan')
def rescan_videos():
    """重新扫描视频文件的API接口"""
    # 获取请求参数中的文件夹路径
    folder = request.args.get('folder', player.config['default_target_folder'])
    
    # 确保已登录
    if not player.token and not player.login():
        return jsonify({"error": "AList登录失败"}), 500
    
    # 重新扫描视频
    videos = player.rescan_videos(folder)
    
    return jsonify({
        "message": "扫描完成",
        "total_videos": len(videos)
    })

@app.route('/api/config', methods=['GET'])
def manage_config():
    """管理配置的API接口"""
    # 声明player为全局变量，在函数开始时就声明
    global player
    
    try:
        if request.method == 'GET':
            # 获取配置（隐藏密码）
            config = player.get_config_for_api()
            return jsonify(config)
    except Exception as e:
        return jsonify({"error": f"配置处理失败: {str(e)}"}), 500

@app.route('/api/folders')
def get_folders():
    """获取文件夹列表的API接口"""
    # 获取请求参数中的路径，默认为根目录
    path = request.args.get('path', '/')
    
    # 确保已登录
    if not player.token and not player.login():
        return jsonify({"error": "AList登录失败"}), 500
    
    # 获取文件夹列表
    folders = player.get_folders(path)
    
    # 转换为前端需要的格式
    folder_list = [{"name": folder.get("name"), "path": f"{path}/{folder.get('name')}"} for folder in folders]
    
    # 打印调试信息
    print(f"API返回{len(folder_list)}个文件夹")
    print(f"返回的文件夹列表: {folder_list}")
    
    return jsonify({
        "folders": folder_list
    })

@app.route('/api/video-count')
def get_video_count():
    """获取指定文件夹的视频数量"""
    # 获取请求参数中的文件夹路径
    folder = request.args.get('folder', player.config['default_target_folder'])
    
    # 确保已登录
    if not player.token and not player.login():
        return jsonify({"error": "AList登录失败"}), 500
    
    # 尝试从缓存加载指定文件夹的视频
    cache_loaded = player.load_videos_from_cache(folder)
    
    if cache_loaded:
        return jsonify({
            "folder": folder,
            "total_videos": len(player.all_videos)
        })
    else:
        return jsonify({
            "folder": folder,
            "total_videos": 0,
            "message": "缓存中没有找到该文件夹的视频，建议重新扫描"
        })

if __name__ == '__main__':
    # 创建templates文件夹（如果不存在）
    if not os.path.exists('templates'):
        os.makedirs('templates')
    
    # 启动Flask应用
    print("启动AList随机视频播放器Web服务器...")
    print("访问 http://localhost:5001 开始使用")
    app.run(debug=True, host='0.0.0.0', port=5001)
