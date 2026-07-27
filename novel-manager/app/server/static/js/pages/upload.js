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
  var pendingFile = null;

  // 元数据校验相关
  var metadataModal = document.getElementById('metadata-modal');
  var previewUrl = uploadForm.dataset.previewUrl || '/api/books/upload-preview';
  var confirmUrl = uploadForm.dataset.confirmUrl || '/api/books/upload-confirm';
  var cancelUrl = uploadForm.dataset.cancelUrl || '/api/books/upload-cancel';
  var pendingMetadata = null;

  // 正则示例按钮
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

  function deriveTitle(filename) {
    var lastDot = filename.lastIndexOf('.');
    return lastDot > 0 ? filename.substring(0, lastDot) : filename;
  }

  // ── 两阶段上传流程 ──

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

    errorDiv.classList.add('hidden');
    successDiv.classList.add('hidden');

    var title = deriveTitle(file.name);

    // 阶段 0：检测重复书名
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
            pendingFile = file;
            showDuplicateModal(resp.existing, file);
            return;
          }
        } catch (err) { /* JSON 解析失败时视为无重复，继续上传 */ }
      }
      // 无重复 → 进入元数据预览阶段
      doPreview(file);
    });

    xhrCheck.addEventListener('error', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';
      doPreview(file);  // 检测失败不阻塞上传
    });

    xhrCheck.send();
  });

  // ── 阶段 1：提取元数据预览 ──
  function doPreview(file) {
    uploadBtn.disabled = true;
    uploadBtn.innerHTML = '<span class="spinner-small"></span> 提取元数据...';
    progressWrapper.classList.add('visible');
    progressFill.style.width = '30%';
    progressPercent.textContent = '提取中';

    var formData = new FormData();
    formData.append('file', file);

    var xhr = new XMLHttpRequest();
    xhr.open('POST', previewUrl, true);

    xhr.upload.addEventListener('progress', function(e) {
      if (e.lengthComputable) {
        var pct = 30 + Math.round((e.loaded / e.total) * 30);  // 30-60%
        progressFill.style.width = pct + '%';
      }
    });

    xhr.addEventListener('load', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';
      progressFill.style.width = '0%';
      progressPercent.textContent = '0%';
      progressWrapper.classList.remove('visible');

      if (xhr.status === 200) {
        try {
          var resp = JSON.parse(xhr.responseText);
          pendingMetadata = resp.metadata;
          showMetadataModal(pendingMetadata);
        } catch (err) {
          showError('元数据解析失败，请重试。');
        }
      } else {
        try {
          var errResp = JSON.parse(xhr.responseText);
          showError(errResp.error || '元数据提取失败。');
        } catch (err) {
          showError('元数据提取失败（HTTP ' + xhr.status + '）。');
        }
      }
    });

    xhr.addEventListener('error', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';
      progressWrapper.classList.remove('visible');
      showError('网络错误，请检查连接后重试。');
    });

    xhr.send(formData);
  }

  // ── 元数据校验弹窗 ──
  function showMetadataModal(metadata) {
    // 如果是从重复检测弹窗跳转来的，显示警告
    var dupWarn = document.getElementById('meta-dup-warning');
    if (dupWarn) {
      dupWarn.style.display = window._dupSkipCheck ? 'block' : 'none';
    }

    // 填充表单
    document.getElementById('meta-title').value = metadata.title || '';
    document.getElementById('meta-author').value = metadata.author_sort || '';
    document.getElementById('meta-language').value = metadata.language || 'zh-CN';
    document.getElementById('meta-pubdate').value = metadata.pubdate || '';
    document.getElementById('meta-status').value = '连载中';
    document.getElementById('meta-rating').value = '0';

    // EPUB 特有字段
    var epubFields = document.getElementById('meta-epub-fields');
    var txtFields = document.getElementById('meta-txt-fields');
    if (metadata.source_format === 'EPUB') {
      epubFields.style.display = 'block';
      txtFields.style.display = 'none';
      document.getElementById('meta-description').value = metadata.description || '';
      document.getElementById('meta-isbn').value = metadata.isbn || '';
      document.getElementById('meta-publisher').value = metadata.publisher || '';
    } else {
      epubFields.style.display = 'none';
      txtFields.style.display = 'block';
      document.getElementById('meta-description-txt').value = metadata.description || '';
    }

    metadataModal.classList.add('open');
  }

  function closeMetadataModal() {
    metadataModal.classList.remove('open');
  }

  window.closeMetadataModal = closeMetadataModal;

  // ── 确认元数据，进入阶段 2 ──
  window.confirmMetadataUpload = function() {
    var title = document.getElementById('meta-title').value.trim();
    if (!title) {
      showError('书名不能为空');
      closeMetadataModal();
      return;
    }

    // 构建确认元数据
    // 简介字段：EPUB 用 meta-description，TXT 用 meta-description-txt
    var descEl = document.getElementById('meta-description') || document.getElementById('meta-description-txt');
    var confirmed = {
      title: title,
      author_sort: document.getElementById('meta-author').value.trim() || 'Unknown',
      description: descEl ? descEl.value.trim() : '',
      isbn: (document.getElementById('meta-isbn') || {}).value || '',
      publisher: (document.getElementById('meta-publisher') || {}).value || '',
      language: document.getElementById('meta-language').value.trim() || 'zh-CN',
      pubdate: document.getElementById('meta-pubdate').value.trim() || '',
      status: document.getElementById('meta-status').value || '连载中',
      rating: parseFloat(document.getElementById('meta-rating').value) || 0,
      tags: document.getElementById('meta-tags').value.trim() || '未分类',
      source_format: pendingMetadata.source_format,
      preview_temp_path: pendingMetadata.preview_temp_path,
      file_size: pendingMetadata.file_size,
      filename: pendingMetadata.filename,
    };
    // 如果用户确认了是重复但非同一本书，标记跳过重复检测
    if (window._dupSkipCheck) {
      confirmed.skip_duplicate_check = true;
      window._dupSkipCheck = false;  // 重置标记，避免影响后续上传
    }

    // 处理作者列表
    var authorRaw = document.getElementById('meta-author').value.trim();
    if (authorRaw && authorRaw !== 'Unknown') {
      confirmed.authors = authorRaw.split(',').map(function(s) { return s.trim(); }).filter(Boolean);
    } else {
      confirmed.authors = [];
    }

    closeMetadataModal();
    doConfirmUpload(confirmed);
  };

  // ── 取消上传 ──
  window.cancelMetadataUpload = function() {
    closeMetadataModal();
    // 清理临时文件
    if (pendingMetadata && pendingMetadata.preview_temp_path) {
      fetch(cancelUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ temp_path: pendingMetadata.preview_temp_path })
      }).catch(function() {});
    }
    pendingMetadata = null;
    resetForm();
    showError('已取消上传');
  };

  // ── 阶段 2：确认上传（章节处理 + 入库）──
  function doConfirmUpload(metadata) {
    uploadBtn.disabled = true;
    uploadBtn.innerHTML = '<span class="spinner-small"></span> 处理中...';
    progressWrapper.classList.add('visible');
    progressFill.style.width = '60%';
    progressPercent.textContent = '处理章节...';

    // 读取自定义章节正则
    var chapterRegex = document.getElementById('chapter-regex');
    var chapterRegexGroup = document.getElementById('chapter-regex-group');
    var payload = { metadata: metadata };
    if (chapterRegex && chapterRegex.value.trim()) {
      payload.chapter_regex = chapterRegex.value.trim();
    }
    if (chapterRegexGroup) {
      payload.chapter_regex_group = chapterRegexGroup.value;
    }

    var xhr = new XMLHttpRequest();
    xhr.open('POST', confirmUrl, true);
    xhr.setRequestHeader('Content-Type', 'application/json');

    xhr.addEventListener('load', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';

      if (xhr.status >= 200 && xhr.status < 300) {
        progressFill.style.width = '100%';
        progressPercent.textContent = '完成';

        try {
          var resp = JSON.parse(xhr.responseText);
          if (resp.book_id) {
            var bookDetailBase = uploadForm.dataset.bookDetailUrl || '/book/';
            var detailUrl = bookDetailBase.replace(/\/0$|\/0\//, '/' + resp.book_id + '/');
            if (detailUrl === bookDetailBase) {
              detailUrl = bookDetailBase.replace(/\/?$/, '/') + resp.book_id;
            }
            window.location.href = detailUrl;
          }
        } catch (err) {
          window.location.reload();
        }
      } else {
        progressWrapper.classList.remove('visible');
        try {
          var errResp = JSON.parse(xhr.responseText);
          showError(errResp.error || '处理失败，请重试。');
        } catch (err) {
          showError('处理失败（HTTP ' + xhr.status + '），请重试。');
        }
      }
    });

    xhr.addEventListener('error', function() {
      uploadBtn.disabled = false;
      uploadBtn.textContent = '开始上传';
      progressWrapper.classList.remove('visible');
      showError('网络错误，请检查连接后重试。');
    });

    xhr.send(JSON.stringify(payload));
  }

  // ── 重复检测弹窗（保持不变）──
  function showDuplicateModal(existing, file) {
    document.getElementById('dup-new-title').textContent = deriveTitle(file.name);
    document.getElementById('dup-new-filename').textContent = file.name;
    document.getElementById('dup-new-size').textContent = formatFileSize(file.size);
    document.getElementById('dup-new-format').textContent = file.name.split('.').pop().toUpperCase();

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

  function closeDuplicateModal() {
    duplicateModal.classList.remove('active');
    pendingFile = null;
    resetForm();
  }
  window.closeDuplicateModal = closeDuplicateModal;

  dupForceBtn.addEventListener('click', function() {
    duplicateModal.classList.remove('active');
    if (pendingFile) {
      var file = pendingFile;
      pendingFile = null;
      // 标记跳过重复检测，传到底层 preview 流程
      window._dupSkipCheck = true;
      doPreview(file);
    }
  });

  duplicateModal.addEventListener('click', function(e) {
    if (e.target === duplicateModal) {
      closeDuplicateModal();
    }
  });

  // 元数据弹窗遮罩点击关闭
  metadataModal.addEventListener('click', function(e) {
    if (e.target === metadataModal) {
      window.cancelMetadataUpload();
    }
  });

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
