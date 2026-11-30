# MoviePilot-Plugins-V3
## 订阅助手
粘贴 custom_patch.py 文件
新增如下代码


```python
# 1. 在文件顶部导入补丁
from .custom_patch import apply_all_patches

class SubscribeAssistantEnhanced(_PluginBase):
    # ... 很多原来的代码 ...

    def init_plugin(self, config: dict = None):
        # ... 原来的初始化逻辑 ...
        # 确保所有内置组件（如 _config 和 _downloadhistory_oper）都已经加载完毕
        
        # ========================================================
        # 【魔改注入点】：在最后注入所有补丁
        # ========================================================
        apply_all_patches(self)
```

## 订阅规则自动填充
粘贴 custom_best_version_patch.py 文件
新增如下代码

```python
# 1. 在文件顶部导入补丁
from .custom_best_version_patch import apply_patch

class SubscribeAssistantEnhanced(_PluginBase):
    # ... 很多原来的代码 ...

    def init_plugin(self, config: dict = None):
        # ... 原来的初始化逻辑 ...
        # 确保所有内置组件（如 _config 和 _downloadhistory_oper）都已经加载完毕
        
        # ========================================================
        # 【魔改注入点】：在最后注入所有补丁
        # ========================================================
        apply_patch(self)
```