(function() {
  'use strict';
  var uploadZone = document.getElementById('upload-zone');
  var fileInput = document.getElementById('file-input');
  var uploadForm = document.getElementById('upload-form');
  var progressWrapper = document.getElementById('progress-wrapper');
  var progressFill = document.getElementById('progress-fill');
  var progressPercent = document.getElementById('progress-percent');
  var progressFilename = document.getElementById('progress-filename');
  var uploadBtn = document.getElementById('upload-btn');
  var errorDiv = document.getElementById('upload-error');
  var successDiv = document.getElementById('upload-success');

  // 重复检测相关
  var duplicateModal = document.getElementById('duplicate-modal');
  var dupForceBtn = document.getElementById('dup-force-btn');
  var checkDuplicateUrl = uploadForm.dataset.checkDuplicateUrl || '/api/books/check-duplicate';
  var pendingFile = null;  // 暂存待上传的文件引用

  // 正则示例按钮 — 点击填入输入框
  var regexExamples = document.querySelectorAll('.regex-example-btn');
  regexExamples.forEach(function(btn) {
    btn.addEventListener('click', function() {
      var regexInput = document.getElementById('chapter-regex');
      if (regexInput) {
        regexInput.value = btn.dataset.regex;
        regexInput.focus();
      }
    });
  });

  // 点击上传区域触发文件选择
  uploadZone.addEventListener('click', function(e) {
    if (e.target !== fileInput) {
      fileInput.click();
    }
  });

  // 文件选择后更新显示
  fileInput.addEventListener('change', function() {
    if (fileInput.files.length > 0) {
      progressFilename.textContent = fileInput.files[0].name;
      uploadZone.querySelector('.upload-zone-text').textContent = '已选择: ' + fileInput.files[0].name;
      uploadZone.querySelector('.upload-zone-hint').textContent =
        '文件大小: ' + formatFileSize(fileInput.files[0].size);
    }
  });

  // 拖放事件
  ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(function(eventName) {
    uploadZone.addEventListener(eventName, function(e) {
      e.preventDefault();
      e.stopPropagation();
    });
  });

  uploadZone.addEventListener('dragenter', function() {
    uploadZone.classList.add('drag-over');
  });
  uploadZone.addEventListener('dragover', function() {
    uploadZone.classList.add('drag-over');
  });
  uploadZone.addEventListener('dragleave', function() {
    uploadZone.classList.remove('drag-over');
  });

  uploadZone.addEventListener('drop', function(e) {
    uploadZone.classList.remove('drag-over');
    var files = e.dataTransfer.files;
    if (files.length > 0) {
      var file = files[0];
      var ext = file.name.split('.').pop().toLowerCase();
      if (ext === 'txt' || ext === 'epub') {
        fileInput.files = files;
        progressFilename.textContent = file.name;
        uploadZone.querySelector('.upload-zone-text').textContent = '已选择: ' + file.name;
        uploadZone.querySelector('.upload-zone-hint').textContent =
          '文件大小: ' + formatFileSize(file.size);
      } else {
        showError('不支持的文件格式：' + ext + '，请上传 .txt 或 .epub 文件。');
      }
    }
  });

  // 从文件名推导书名（去掉扩展名）
  function deriveTitle(filename) {
    var lastDot = filename.lastIndexOf('.');
    return lastDot > 0 ? filename.substring(0, lastDot) : filename;
  }

  // 表单提交 — 先检测重复，再执行上传
  uploadForm.addEventListener('submit', function(e) {
    e.preventDefault();

    if (!fileInput.files.length) {
      showError('请先选择要上传的文件。');
      return;
    }

    var file = fileInput.files[0];
    var ext = file.name.split('.').pop().toLowerCase();
    if (ext !== 'txt' && ext !== 'epub') {
      showError('不支持的文件格式：' + ext + '，请上传 .txt 或 .epub 文件。');
      return;
    }

    // 隐藏之前的错误/成功消息
    errorDiv.classList.add('hidden');
    successDiv.classList.add('hidden');

    var title = deriveTitle(file.name);

    // 第一步：检测书名是否已存在
    uploadBtn.disabled = true;
    uploadBtn.innerHTML = '<span class="spinner-small"></span> 检测重复中...';

    var checkUrl = checkDuplicateUrl + '?title=' + encodeURIComponent(title);
    var xhrCheck = new XMLHttpRequest();
    xhrCheck.open('GET', checkUrl, true);

    xhrCheck.addEventListener('load', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';

      if (xhrCheck.status === 200) {
        try {
          var resp = JSON.parse(xhrCheck.responseText);
          if (resp.exists) {
            // 发现同名书籍，显示对比弹窗
            pendingFile = file;
            showDuplicateModal(resp.existing, file);
            return;
          }
        } catch (err) {
          // JSON 解析失败，继续上传
        }
      }
      // 无重复或检测失败，直接上传
      doUpload(file);
    });

    xhrCheck.addEventListener('error', function() {
      // 检测失败，直接上传（不阻塞用户）
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';
      doUpload(file);
    });

    xhrCheck.send();
  });

  // 显示重复对比弹窗
  function showDuplicateModal(existing, file) {
    // 待上传信息
    document.getElementById('dup-new-title').textContent = deriveTitle(file.name);
    document.getElementById('dup-new-filename').textContent = file.name;
    document.getElementById('dup-new-size').textContent = formatFileSize(file.size);
    document.getElementById('dup-new-format').textContent = file.name.split('.').pop().toUpperCase();

    // 已有书记信息
    var ex = existing;
    document.getElementById('dup-existing-title').textContent = ex.title || '—';
    document.getElementById('dup-existing-author').textContent =
      (ex.authors && ex.authors.length) ? ex.authors.map(function(a) { return a.name; }).join('、') : '未知';
    document.getElementById('dup-existing-format').textContent = ex.source_format || '—';
    document.getElementById('dup-existing-chapters').textContent =
      (ex.chapter_count != null) ? ex.chapter_count + ' 章' : '—';
    document.getElementById('dup-existing-words').textContent =
      ex.word_count ? (ex.word_count > 10000 ? (ex.word_count / 10000).toFixed(1) + '万字' : ex.word_count + '字') : '—';
    document.getElementById('dup-existing-language').textContent = ex.language || '—';
    document.getElementById('dup-existing-date').textContent =
      ex.timestamp ? ex.timestamp.substring(0, 10) : '—';

    duplicateModal.classList.add('active');
  }

  // 关闭重复对比弹窗
  window.closeDuplicateModal = function() {
    duplicateModal.classList.remove('active');
    pendingFile = null;
    resetForm();
  };

  // 确认上传（非同一本书）
  dupForceBtn.addEventListener('click', function() {
    duplicateModal.classList.remove('active');
    if (pendingFile) {
      var file = pendingFile;
      pendingFile = null;
      doUpload(file);
    }
  });

  // 点击遮罩关闭弹窗
  duplicateModal.addEventListener('click', function(e) {
    if (e.target === duplicateModal) {
      closeDuplicateModal();
    }
  });

  // 实际执行上传
  function doUpload(file) {
    // 显示进度条
    progressWrapper.classList.add('visible');
    uploadBtn.disabled = true;
    uploadBtn.textContent = '上传中...';

    var formData = new FormData();
    formData.append('file', file);

    // 读取自定义章节正则选项
    var chapterRegex = document.getElementById('chapter-regex');
    var chapterRegexGroup = document.getElementById('chapter-regex-group');
    if (chapterRegex && chapterRegex.value.trim()) {
      formData.append('chapter_regex', chapterRegex.value.trim());
    }
    if (chapterRegexGroup) {
      formData.append('chapter_regex_group', chapterRegexGroup.value);
    }

    var xhr = new XMLHttpRequest();
    xhr.open('POST', uploadForm.action, true);

    // 进度事件
    xhr.upload.addEventListener('progress', function(e) {
      if (e.lengthComputable) {
        var percent = Math.round((e.loaded / e.total) * 100);
        progressFill.style.width = percent + '%';
        progressPercent.textContent = percent + '%';
      }
    });

    xhr.addEventListener('load', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';

      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          var response = JSON.parse(xhr.responseText);
          if (response.redirect) {
            window.location.href = response.redirect;
          } else if (response.book_id) {
            var bookDetailBase = uploadForm.dataset.bookDetailUrl || '/book/';
            // 使用安全的 URL 拼接：确保不会错误替换路径中的其他 '0' 字符
            var detailUrl = bookDetailBase.replace(/\/0$|\/0\//, '/' + response.book_id + '/');
            // 如果未成功替换（URL 中无占位 0），直接拼接
            if (detailUrl === bookDetailBase) {
              detailUrl = bookDetailBase.replace(/\/?$/, '/') + response.book_id;
            }
            window.location.href = detailUrl;
          } else {
            successDiv.textContent = '上传成功！';
            successDiv.classList.remove('hidden');
            progressWrapper.classList.remove('visible');
            resetForm();
          }
        } catch (err) {
          window.location.reload();
        }
      } else {
        try {
          var errResponse = JSON.parse(xhr.responseText);
          showError(errResponse.error || '上传失败，请重试。');
        } catch (err) {
          showError('上传失败（HTTP ' + xhr.status + '），请重试。');
        }
        progressWrapper.classList.remove('visible');
      }
    });

    xhr.addEventListener('error', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';
      showError('网络错误，请检查连接后重试。');
      progressWrapper.classList.remove('visible');
    });

    xhr.send(formData);
  }

  function showError(message) {
    errorDiv.textContent = message;
    errorDiv.classList.remove('hidden');
  }

  function resetForm() {
    fileInput.value = '';
    progressFill.style.width = '0%';
    progressPercent.textContent = '0%';
    progressFilename.textContent = '';
    uploadBtn.disabled = false;
    uploadBtn.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line></svg> 开始上传';
    uploadZone.querySelector('.upload-zone-text').textContent = '点击选择文件，或将文件拖放到此处';
    uploadZone.querySelector('.upload-zone-hint').textContent = '支持 .txt 和 .epub 格式';
  }

  function formatFileSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  }
})();
