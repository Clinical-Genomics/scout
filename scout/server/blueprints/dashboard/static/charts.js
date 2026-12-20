var bkgColors = ["#FDB45C", "#949FB1", "#44449B", "#F7464A", "#00b0f0", "#46BFBD"];
var hoverColors = ["#FFC870", "#A8B3C5", "#353578", "#FF5A5E", "#0287b8", "#5AD3D1"];

function createChart(ctx, chartData) {
  //plots the chart
  new Chart(ctx, chartData);
}

function analysisTypeData(analysis_types) {
  //creates data for the general samples (WGS/WES) stats chart
  var labels = analysis_types.map(function (analysis_types) {
    return analysis_types.name.toUpperCase();
  });
  var colors = {
    "bkgColors": {
      "WES": "#46bfbd",
      "WGS": "#fdb45c",
      "PANEL": "#44449B",
			"PANEL-UMI": "#949fb1",
			"WTS": "#f7464A"
    },
    "hoverColors": {
      "WES": "#5ad3d1",
      "WGS": "#ffc870",
      "PANEL": "#353578",
			"PANEL-UMI": "#a8b3c5",
			"WTS": "#ff5a5e"
    }
  };
  var bkg = [];
  var hover = [];
  var _iteratorNormalCompletion = true;
  var _didIteratorError = false;
  var _iteratorError = undefined;

  try {
    for (var _iterator = labels[Symbol.iterator](), _step; !(_iteratorNormalCompletion = (_step = _iterator.next()).done); _iteratorNormalCompletion = true) {
      var label = _step.value;
      bkg.push(colors["bkgColors"][label]);
      hover.push(colors["hoverColors"][label]);
    }
  } catch (err) {
    _didIteratorError = true;
    _iteratorError = err;
  } finally {
    try {
      if (!_iteratorNormalCompletion && _iterator.return != null) {
        _iterator.return();
      }
    } finally {
      if (_didIteratorError) {
        throw _iteratorError;
      }
    }
  }

  var chart_data = {
    type: "pie",
    data: {
      labels: labels,
      datasets: [{
        data: analysis_types.map(function (analysis_types) {
          return analysis_types.count;
        }),
        backgroundColor: bkg,
        hoverBackgroundColor: hover
      }]
    },
    options: {
      responsive: true
    }
  };
  return chart_data;
}

function casesType(cases) {
  //creates data for the general cases stats chart
  var labels = cases.map(function (cases) {
    return cases.status;
  });
  var bkg = [];
  var hover = [];
  labels.forEach(function (item, index) {
		bkg.push(bkgColors[index]);
    hover.push(hoverColors[index]);
  });
  var chart_data = {
    type: "doughnut",
    data: {
      labels: labels,
      datasets: [{
        data: cases.map(function (cases) {
          return cases.count;
        }),
        backgroundColor: bkg,
        hoverBackgroundColor: hover
      }]
    }
  };
  return chart_data;
}

function pedigreeTypes(pedigree) {
  var labels = pedigree.map(function (pedigree) {
    return pedigree.title;
  });
  var bkg = [];
  var hover = [];
  labels.forEach(function (item, index) {
    bkg.push(bkgColors[index]);
    hover.push(hoverColors[index]);
  });
  var chart_data = {
    type: "pie",
    data: {
      labels: labels,
      datasets: [{
        data: pedigree.map(function (pedigree) {
          return pedigree.count;
        }),
        backgroundColor: bkg,
        hoverBackgroundColor: hover
      }]
    }
  };
  return chart_data;
}

function casesDetailed(overview, all_cases) {
  var labels = overview.map(function (overview) {
    return overview.title;
  });
  var bkg = [];
  var hover = [];
  labels.forEach(function (item, index) {
		ncol = bkgColors.length;
    bkg.push(bkgColors[index % ncol]);
  });
  var chart_data = {
    type: "bar",
    data: {
      labels: labels,
      datasets: [{
        data: overview.map(function (overview) {
          return overview.count * 100 / all_cases;
        }),
				label: "Case percentage",
        backgroundColor: bkg,
        hoverBackgroundColor: hover
      }]
    },
    options: {
			indexAxis: 'y',
			tooltips: {
				callbacks: {
					label: function label(tooltipItems) {
						return Math.round(Number(tooltipItems.value) * all_cases / 100);
					}
				}
			},
			scales: {
				x: {
					ticks: {
						min: 0,
						max: 100,
						callback: function callback(value) {
							return value + "%";
						}
					},
					title: {
						display: true,
						text: "Case percentage",
						font: 20
					}
				},
				y: {
					ticks: {
						autoSkip: false
					}
				}
			},
			plugins:
				{
					legend: {
						display: false
					}
				}
    }
  };
  return chart_data;
}

// Case flow: cases loaded, solved and archived over time, their outcome and how long they took
var caseFlowViews = {
  flow: {
    yTitle: "Cases",
    series: [
      {key: "loaded", label: "Loaded", color: "#4F4FB8"},
      {key: "assigned", label: "First assigned", color: "#9C2F5A"},
      {key: "solved", label: "Solved", color: "#00948F"},
      {key: "archived", label: "Archived", color: "#C7701A"}
    ]
  },
  outcome: {
    yTitle: "Share of cases loaded",
    series: [
      {key: "solved", label: "Solved", color: "#00948F"},
      {key: "archived", label: "Archived", color: "#C7701A"},
      {key: "open_assigned", label: "Open, assigned", color: "#9C2F5A"},
      {key: "never_assigned", label: "Never assigned", color: "#8A93A3"}
    ]
  },
  durations: {
    yTitle: "Days since loaded (median)",
    series: [
      {key: "assigned", label: "Until first assigned", color: "#9C2F5A"},
      {key: "closed", label: "Until solved or archived", color: "#C7701A", dash: [6, 4]}
    ]
  }
};

function caseFlowLabels(flow, granularity) {
  // Months, or the years they fall in
  if (granularity !== "year") return flow.months.slice();
  var years = [];
  flow.months.forEach(function (month) {
    var year = month.slice(0, 4);
    if (years.indexOf(year) === -1) years.push(year);
  });
  return years;
}

function sumPerPeriod(flow, counts, labels, granularity) {
  // Sum monthly counts into the given periods
  if (granularity !== "year") return counts.slice();
  var sums = labels.map(function () { return 0; });
  flow.months.forEach(function (month, index) {
    sums[labels.indexOf(month.slice(0, 4))] += counts[index];
  });
  return sums;
}

function cumulative(values) {
  var total = 0;
  return values.map(function (value) { total += value; return total; });
}

function caseFlowData(flow, view, granularity, isCumulative) {
  // Return {labels, series: [{..series, values, details}]} for a view of the case flow
  var labels = caseFlowLabels(flow, granularity);
  var series = caseFlowViews[view].series.map(function (series) {
    var values, details;
    if (view === "durations") {
      var perPeriod = flow.durations[series.key];
      details = granularity === "year"
        ? labels.map(function (year) { return perPeriod.year[year] || null; })
        : perPeriod.month;
      values = details.map(function (stats) { return stats ? stats.median : null; });
    } else {
      var counts = view === "outcome" ? flow.outcome[series.key] : flow[series.key];
      values = sumPerPeriod(flow, counts, labels, granularity);
      if (view === "flow" && isCumulative) values = cumulative(values);
      details = values;
    }
    return Object.assign({}, series, {values: values, details: details});
  });
  if (view === "outcome") {
    // Shares of all cases loaded in each period
    var totals = labels.map(function (_, index) {
      return series.reduce(function (sum, s) { return sum + s.details[index]; }, 0);
    });
    series.forEach(function (s) {
      s.values = s.details.map(function (count, index) {
        return totals[index] ? Math.round(1000 * count / totals[index]) / 10 : null;
      });
    });
  }
  return {labels: labels, series: series};
}

function caseFlowChart(flow, view, granularity, isCumulative) {
  var data = caseFlowData(flow, view, granularity, isCumulative);
  var isOutcome = view === "outcome";
  return {
    type: isOutcome ? "bar" : "line",
    data: {
      labels: data.labels,
      datasets: data.series.map(function (series) {
        return {
          label: series.label,
          data: series.values,
          details: series.details,
          borderColor: series.color,
          backgroundColor: series.color,
          borderDash: series.dash || [],
          borderWidth: isOutcome ? 0 : 2,
          borderRadius: isOutcome ? 2 : 0,
          pointRadius: data.labels.length > 36 ? 0 : 3,
          pointHoverRadius: 5,
          spanGaps: false,
          tension: 0
        };
      })
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: {mode: "index", intersect: false},
      scales: {
        x: {stacked: isOutcome, grid: {display: false}},
        y: {
          stacked: isOutcome,
          beginAtZero: true,
          max: isOutcome ? 100 : undefined,
          ticks: {precision: 0, callback: function (value) { return isOutcome ? value + "%" : value; }},
          title: {display: true, text: caseFlowViews[view].yTitle}
        }
      },
      plugins: {
        legend: {
          position: "top",
          align: "start",
          labels: isOutcome ? {} : {usePointStyle: true, pointStyle: "line", pointStyleWidth: 30}
        },
        tooltip: {
          callbacks: {
            label: function (item) {
              var detail = item.dataset.details[item.dataIndex];
              if (view === "outcome") return item.dataset.label + ": " + item.formattedValue + "% (" + detail + " cases)";
              if (view === "durations") {
                if (!detail) return item.dataset.label + ": no cases";
                return item.dataset.label + ": median " + detail.median + " days (" + detail.p25 + "–" + detail.p75 + ", " + detail.n + " cases)";
              }
              return item.dataset.label + ": " + item.formattedValue;
            }
          }
        }
      }
    }
  };
}

function updateCaseFlowTable(table, flow, view, granularity, isCumulative) {
  // Fill the table view of the case flow chart, newest period first
  var data = caseFlowData(flow, view, granularity, isCumulative);
  var head = table.querySelector("thead tr");
  head.innerHTML = "";
  ["Period"].concat(data.series.map(function (s) { return s.label; })).forEach(function (title) {
    var th = document.createElement("th");
    th.textContent = title;
    head.appendChild(th);
  });
  var tbody = table.querySelector("tbody");
  tbody.innerHTML = "";
  for (var row = data.labels.length - 1; row >= 0; row--) {
    var tr = document.createElement("tr");
    var cells = [data.labels[row]].concat(data.series.map(function (s) {
      var detail = s.details[row];
      if (view === "outcome") return detail + " (" + (s.values[row] === null ? 0 : s.values[row]) + "%)";
      if (view === "durations") return detail ? detail.median + " days (" + detail.p25 + "–" + detail.p75 + ", n=" + detail.n + ")" : "–";
      return s.values[row];
    }));
    cells.forEach(function (value) {
      var td = document.createElement("td");
      td.textContent = value;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  }
}
